"""Genera una plantilla CloudFormation de dos etapas. No necesita credenciales."""
import json
from verify import names


def ref(key):
    return {'Ref': key}


def attr(key, prop='Arn'):
    return {'Fn::GetAtt': [key, prop]}


def template(cidr, tag=None):
    resources, outputs = {}, {}

    def add(key, kind, **props):
        resources[key] = {'Type': 'AWS::'+kind, 'Properties': props}
        return ref(key)

    def role(key, **kwargs):
        add(key, 'IAM::Role', AssumeRolePolicyDocument={
            'Version':'2012-10-17','Statement':[{'Effect':'Allow',
            'Principal':{'Service':'ecs-tasks.amazonaws.com'},'Action':'sts:AssumeRole'}]}, **kwargs)
        return attr(key)

    def output(key,value):
        outputs[key]={'Value':value}

    for n in names:
        k=n.title()+'Repo'
        add(k,'ECR::Repository',EmptyOnDelete=True,ImageTagMutability='IMMUTABLE')
        output(k,attr(k,'RepositoryUri'))
    if tag:
        vpc=add('Vpc','EC2::VPC',CidrBlock='10.71.0.0/16',EnableDnsSupport=True,EnableDnsHostnames=True)
        subnet=add('Subnet','EC2::Subnet',VpcId=vpc,CidrBlock='10.71.1.0/24')
        gateway=add('Gateway','EC2::InternetGateway')
        add('Attach','EC2::VPCGatewayAttachment',VpcId=vpc,InternetGatewayId=gateway)
        rt=add('Routes','EC2::RouteTable',VpcId=vpc)
        add('Route','EC2::Route',RouteTableId=rt,DestinationCidrBlock='0.0.0.0/0',GatewayId=gateway)
        resources['Route']['DependsOn']='Attach'
        add('Association','EC2::SubnetRouteTableAssociation',RouteTableId=rt,SubnetId=subnet)
        cluster=add('Cluster','ECS::Cluster')
        output('Cluster',cluster)
        execution=role('Execution',ManagedPolicyArns=[{'Fn::Sub':
            'arn:${AWS::Partition}:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy'}])
        for port,n in enumerate(names,8000):
            k=n.title()
            table=add(k+'Table','DynamoDB::Table',BillingMode='PAY_PER_REQUEST',
                AttributeDefinitions=[dict(AttributeName='id',AttributeType='S')],
                KeySchema=[dict(AttributeName='id',KeyType='HASH')])
            actions=['GetItem','PutItem','Scan']
            if n!='auth':
                actions.append('DeleteItem')
            taskrole=role(k+'Role',Policies=[dict(PolicyName='OwnTable',PolicyDocument={
                'Version':'2012-10-17','Statement':[dict(Effect='Allow',Resource=attr(k+'Table'),
                Action=['dynamodb:'+a for a in actions])]})])
            sg=add(k+'Group','EC2::SecurityGroup',VpcId=vpc,GroupDescription=n+' demo',
                SecurityGroupIngress=[dict(IpProtocol='tcp',FromPort=port,ToPort=port,CidrIp=cidr)])
            logs=add(k+'Logs','Logs::LogGroup',RetentionInDays=1)
            container=dict(Name=n,Essential=True,Image={'Fn::Join':['',[attr(k+'Repo','RepositoryUri'),':',tag]]},
                PortMappings=[dict(ContainerPort=port,Protocol='tcp')],
                Environment=[dict(Name='DB_BACKEND',Value='dynamodb'),dict(Name='TABLE_NAME',Value=table),
                             dict(Name='AWS_REGION',Value=ref('AWS::Region'))],
                LogConfiguration=dict(LogDriver='awslogs',Options={'awslogs-group':logs,
                    'awslogs-region':ref('AWS::Region'),'awslogs-stream-prefix':'api'}))
            task=add(k+'Task','ECS::TaskDefinition',Cpu='256',Memory='512',NetworkMode='awsvpc',
                RequiresCompatibilities=['FARGATE'],ExecutionRoleArn=execution,TaskRoleArn=taskrole,
                ContainerDefinitions=[container])
            add(k+'Service','ECS::Service',Cluster=cluster,TaskDefinition=task,LaunchType='FARGATE',
                DesiredCount=1,DeploymentConfiguration={'DeploymentCircuitBreaker':{'Enable':True,'Rollback':True}},
                NetworkConfiguration={'AwsvpcConfiguration':dict(AssignPublicIp='ENABLED',Subnets=[subnet],
                                                                SecurityGroups=[attr(k+'Group','GroupId')])})
            resources[k+'Service']['DependsOn']=['Association','Route']
            for suffix,value in [('Service',attr(k+'Service','Name')),('Table',table),('Role',taskrole),('Logs',logs)]:
                output(k+suffix,value)
    return dict(AWSTemplateFormatVersion='2010-09-09',Resources=resources,Outputs=outputs)


if __name__=='__main__':
    print(json.dumps(template('192.0.2.1/32','preview'),indent=2))
