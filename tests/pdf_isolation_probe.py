import json, os, socket, subprocess
from pathlib import Path
# Trusted deployment probe only; refuse to exercise write/fork tests on a host.
status=Path('/proc/self/status').read_text()
assert 'CapBnd:\t0000000000000000' in status and 'NoNewPrivs:\t1' in status
assert 'Seccomp:\t2' in status and not Path('/etc/passwd').exists()
checks={}
checks['no_host_credentials']=not Path('/etc/healthcare-gateway.env').exists()
checks['no_gateway_files']=not Path('/opt/healthcare-privacy-gateway/app/main.py').exists()
checks['no_provider_environment']=not any(k in os.environ for k in ('OPENAI_API_KEY','GATEWAY_API_KEYS','DATABASE_URL','AWS_SECRET_ACCESS_KEY'))
for name,path in [('host_write','/usr/pdf-probe'),('root_write','/pdf-probe'),('tmp_write','/tmp/pdf-probe')]:
    try:
        with open(path,'w') as stream: stream.write('test')
        checks[name+'_blocked']=False
    except OSError: checks[name+'_blocked']=True
try:
    socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    checks['network_blocked']=False
except OSError: checks['network_blocked']=True
try:
    subprocess.run(['/usr/bin/true'],check=True)
    checks['fork_blocked']=False
except OSError: checks['fork_blocked']=True
status=Path('/proc/self/status').read_text()
checks['zero_capabilities']='CapEff:\t0000000000000000' in status and 'CapBnd:\t0000000000000000' in status
checks['seccomp_active']='Seccomp:\t2' in status
checks['no_new_privileges']='NoNewPrivs:\t1' in status
print(json.dumps(checks),flush=True)
assert all(checks.values()), 'Sandbox verification failed'
