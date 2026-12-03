"""Ciclo de vida de la demostración en una cuenta AWS ya autenticada."""
import argparse
import base64
import ipaddress
import json
import secrets
import subprocess
import tempfile
import time
import boto3
from infra import template
from verify import names, ready, create, verify

stack = 'uide-integrador-ecs'
owner = {'Key':'Project','Value':'uide-ecs-demo-v1'}


def outputs():
    data = cf.describe_stacks(StackName=stack)['Stacks'][0]
    if owner not in data.get('Tags', []):
        raise RuntimeError('La pila no pertenece a esta demostración')
    return {v['OutputKey']:v['OutputValue'] for v in data.get('Outputs',[])}


def deploy(ip):
    address=ipaddress.IPv4Address(ip)
    if not address.is_global or address.is_multicast:
        raise ValueError('Usa la IPv4 pública del equipo de demostración')
    cidr=str(address)+'/32'
    tag=secrets.token_hex(6)
    subprocess.run(['docker','info'],check=True,stdout=subprocess.DEVNULL)
    for n in names:
        subprocess.run(['docker','build','--platform','linux/amd64','-t',n+'-api:'+tag,n+'-api'],check=True)
    # create_stack rechaza un nombre existente. Nunca reemplaza una pila ajena.
    cf.create_stack(StackName=stack,TemplateBody=json.dumps(template(cidr)),Tags=[owner])
    cf.get_waiter('stack_create_complete').wait(StackName=stack)
    out=outputs()
    auth=ecr.get_authorization_token()['authorizationData'][0]
    user,password=base64.b64decode(auth['authorizationToken']).split(b':',1)
    with tempfile.TemporaryDirectory() as tmp:
        docker=['docker','--config',tmp]
        subprocess.run(docker+['login','--username',user.decode(),'--password-stdin',auth['proxyEndpoint']],
                       input=password,check=True)
        for n in names:
            uri=out[n.title()+'Repo']
            image=uri+':'+tag
            subprocess.run(docker+['tag',n+'-api:'+tag,image],check=True)
            subprocess.run(docker+['push',image],check=True)
            info=ecr.describe_images(repositoryName=uri.split('/',1)[1],imageIds=[{'imageTag':tag}])
            print(n,info['imageDetails'][0]['imageDigest'])
    cf.update_stack(StackName=stack,TemplateBody=json.dumps(template(cidr,tag)),Capabilities=['CAPABILITY_IAM'])
    cf.get_waiter('stack_update_complete').wait(StackName=stack)
    endpoints(outputs())


def endpoints(out):
    cluster=out['Cluster']
    urls,ids={},{}
    for i,n in enumerate(names):
        service=out[n.title()+'Service']
        arns=ecs.list_tasks(cluster=cluster,serviceName=service,desiredStatus='RUNNING')['taskArns']
        if len(arns)!=1:
            raise RuntimeError('Servicio no estable: '+n)
        task=ecs.describe_tasks(cluster=cluster,tasks=arns)['tasks'][0]
        assert task['launchType']=='FARGATE' and task['lastStatus']=='RUNNING'
        eni=next(d['value'] for a in task['attachments'] for d in a['details'] if d['name']=='networkInterfaceId')
        interface=ec2.describe_network_interfaces(NetworkInterfaceIds=[eni])['NetworkInterfaces'][0]
        ip=interface['Association']['PublicIp']
        urls[n]=f'http://{ip}:{8000+i}'
        ids[n]=arns[0]
        print(n,'FARGATE RUNNING',arns[0].split('/')[-1],urls[n])
    ready(urls,'dynamodb')
    return urls,ids


def check(out):
    urls,before=endpoints(out)
    state=create(urls)
    tables={n:ddb.describe_table(TableName=out[n.title()+'Table'])['Table']['TableArn'] for n in names}
    for n in names:
        k=n.title()
        ident='user#'+state[0]['username'] if n=='auth' else str(state[1][n][1]['id'])
        result=ddb.get_item(TableName=out[k+'Table'],Key={'id':{'S':ident}},
                            ConsistentRead=True,ProjectionExpression='id')
        assert result['Item']['id']['S']==ident
        print(n,'DynamoDB',out[k+'Table'],ident)
        actions=['dynamodb:'+x for x in ('GetItem','PutItem','Scan','DeleteItem','UpdateItem')]
        checks=iam.simulate_principal_policy(PolicySourceArn=out[k+'Role'],ActionNames=actions,
                                             ResourceArns=list(tables.values()))['EvaluationResults']
        assert len(checks)==len(tables)*len(actions)
        for result in checks:
            action=result['EvalActionName'].split(':')[1]
            allowed=result['EvalResourceName']==tables[n] and action!='UpdateItem' and not (n=='auth' and action=='DeleteItem')
            assert (result['EvalDecision']=='allowed')==allowed, result
        print(n,'IAM verificado ·',len(checks),'combinaciones')
        events=logs.filter_log_events(logGroupName=out[k+'Logs'],limit=3)['events']
        assert events, 'Sin registros de '+n
        print(n,'CloudWatch',events[0]['message'][:110])
    services=[out[n.title()+'Service'] for n in names]
    for s in services:
        ecs.update_service(cluster=out['Cluster'],service=s,forceNewDeployment=True)
    ecs.get_waiter('services_stable').wait(cluster=out['Cluster'],services=services,
                                          WaiterConfig={'Delay':15,'MaxAttempts':80})
    urls,after=endpoints(out)
    assert all(before[n]!=after[n] for n in names)
    verify(urls,state)
    print('Persistencia verificada tras sustituir cuatro tareas')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('command',choices=['up','status','test','down'])
    parser.add_argument('--region',default='us-east-1')
    parser.add_argument('--ip')
    args=parser.parse_args()
    session=boto3.Session(region_name=args.region)
    cf,ecr,ecs,ec2,ddb,iam,logs=[session.client(s) for s in
        ('cloudformation','ecr','ecs','ec2','dynamodb','iam','logs')]
    if args.command=='up':
        if not args.ip: parser.error('Falta --ip')
        deploy(args.ip)
    elif args.command=='status':
        endpoints(outputs())
    elif args.command=='test':
        check(outputs())
    elif args.command=='down':
        outputs()
        cf.delete_stack(StackName=stack)
        cf.get_waiter('stack_delete_complete').wait(StackName=stack)
        print('Pila eliminada:',stack)
