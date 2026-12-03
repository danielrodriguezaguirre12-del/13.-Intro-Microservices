"""Pruebas HTTP con datos efímeros. No se imprimen contraseñas."""
import json
import os
import secrets
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

names = ['users','auth','orders','products']
local = {n: f'http://127.0.0.1:{8000+i}' for i,n in enumerate(names)}


def call(base, path, method='GET', body=None, expected=200):
    req = Request(base + path, method=method, headers={'Content-Type':'application/json'},
                  data=json.dumps(body).encode() if body is not None else None)
    try:
        response = urlopen(req, timeout=10)
    except HTTPError as err:
        response = err
    with response:
        data = json.load(response)
        print(method,base+path,response.status,str(data)[:105] if not isinstance(data,list) else f'{len(data)} registros',flush=True)
        if response.status != expected:
            raise RuntimeError(f'Se esperaba HTTP {expected}')
        return data


def ready(urls, backend):
    for n,base in urls.items():
        for attempt in range(60):
            try:
                info=call(base,'/health')
                assert info['db']==backend and info['servicio']==n+'-api'
                break
            except (URLError, TimeoutError, ConnectionError):
                if attempt==59: raise
                time.sleep(1)


def create(urls):
    tag=secrets.token_hex(5)
    auth={'username':'demo'+tag,'password':secrets.token_urlsafe(18)}
    call(urls['auth'],'/register','POST',auth,201)
    call(urls['auth'],'/login','POST',auth)
    call(urls['auth'],'/login','POST',dict(auth,password=secrets.token_urlsafe(18)),401)
    records={}
    for n,body,change in [
        ('users',dict(name='Daniel',email=tag+'@example.org',password=secrets.token_urlsafe()),dict(name='Daniel R.')),
        ('orders',dict(customer='Daniel',product='Teclado',quantity=2,total=50),dict(status='enviado')),
        ('products',dict(name='Teclado',price=25,stock=8),dict(stock=6))]:
        base=urls[n]
        obj=call(base,'/'+n,'POST',body,201)
        assert 'password' not in obj
        if n=='users': call(base,'/'+n,'POST',body,409)
        path='/'+n+'/'+str(obj['id'])
        assert call(base,path)==obj and obj in call(base,'/'+n)
        updated=call(base,path,'PUT',change)
        assert updated=={**obj,**change}
        records[n]=(path,updated)
    return auth,records


def verify(urls,state):
    auth,records=state
    assert any(x['username']==auth['username'] and x['success'] for x in call(urls['auth'],'/logins'))
    assert call(urls['auth'],'/login','POST',auth)['valid']
    for n,(path,obj) in records.items():
        assert call(urls[n],path)==obj
        call(urls[n],path,'DELETE')
        call(urls[n],path,expected=404)
    print('OK · CRUD y autenticación',flush=True)


if __name__=='__main__':
    import subprocess,sys
    ready(local,'sqlite')
    state=create(local)
    if '--recreate' in sys.argv:
        subprocess.run(['docker','compose','up','-d','--force-recreate'],check=True)
        ready(local,'sqlite')
    verify(local,state)
