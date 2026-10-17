import json, subprocess, socket, re
listeners=subprocess.check_output(['ss','-lntp'],text=True)
ports=[]
for line in listeners.splitlines():
    if 'llama-server' in line:
        ports.append(int(line.split()[3].rsplit(':',1)[1]))
assert ports, 'Loaded worker listener missing'
probe="import socket,sys; s=socket.socket(); s.settimeout(2); result=s.connect_ex(('127.0.0.1',int(sys.argv[1]))); s.close(); print(result); sys.exit(0 if result==0 else 1)"
for user in ['root','healthcare-gateway','ollama','ubuntu','nobody','www-data']:
    for port in [11434]+ports:
        r=subprocess.run(['runuser','-u',user,'--','python3','-c',probe,str(port)],capture_output=True,text=True,timeout=5)
        allowed=user in ['root','healthcare-gateway','ollama']
        print(json.dumps({'user':user,'port':port,'connected':r.returncode==0}),flush=True)
        assert (r.returncode==0)==allowed, 'Local access policy mismatch'
print('All API and dynamic-worker access checks passed',flush=True)
