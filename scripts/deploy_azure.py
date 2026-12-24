"""Build a private image and deploy the student pilot, using a signed-in Azure CLI."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / '.pilot' / 'azure'
RG = 'transferworth-student'
APP = ROOT / 'deploy' / 'azure'
CLI = ROOT / '.pilot' / 'azcli' / 'bin' / 'az.cmd'
# Only committed application code and the three release inputs enter the remote build.
CONTEXT = ['src', 'api', 'db', 'scripts', 'alembic', 'alembic.ini', 'config',
           'deploy/Dockerfile', 'deploy/requirements.txt', '.dockerignore',
           'frontend/src', 'frontend/public', 'frontend/index.html', 'frontend/package.json',
           'frontend/package-lock.json', 'frontend/vite.config.js',
           'data/processed/feature_dataset.csv', 'data_T5/big5_player_master_2018_2024.csv',
           'data_T5/cross_league_transfers_2018_2024.csv']


def az(*args, quiet=False):
    executable = str(CLI) if CLI.exists() else shutil.which('az')
    if not executable:
        raise RuntimeError('Install Azure CLI and sign in first.')
    command = [executable, *args, '--only-show-errors', '--output', 'none' if quiet else 'json']
    result = subprocess.run(command, cwd=ROOT, check=True, stdout=None if quiet else subprocess.PIPE,
                            encoding='utf-8')
    return None if quiet or not result.stdout.strip() else json.loads(result.stdout)


def verify_account(sub):
    policies = sub.get('subscriptionPolicies', {})
    quota = re.sub('[^a-z]', '', policies.get('quotaId', '').lower())
    student = 'azureforstudents' in quota or sub.get('displayName') == 'Azure for Students'
    if not student or 'starter' in quota or sub.get('state') != 'Enabled' or policies.get('spendingLimit') != 'On':
        raise RuntimeError('Expected an enabled Azure for Students subscription with spending limit On.')


def preflight(location):
    active = az('account', 'show')
    subscription = active['id']
    if not re.fullmatch(r'[a-fA-F0-9-]{36}', subscription):
        raise RuntimeError('Invalid subscription')
    base = f'https://management.azure.com/subscriptions/{subscription}'
    info = az('rest', '--method', 'get', '--url', base + '?api-version=2022-12-01')
    verify_account(info)
    assignments = az('rest', '--method', 'get', '--url',
                     base + '/providers/Microsoft.Authorization/policyAssignments?api-version=2023-04-01')
    for entry in assignments.get('value', []):
        params = entry['properties'].get('parameters') or {}
        for name, spec in params.items():
            if name.lower() in {'listofallowedlocations', 'allowedlocations'} and spec.get('value'):
                allowed = spec['value']
                print('Allowed locations:', ', '.join(allowed))
                if location not in allowed:
                    raise RuntimeError('Choose an allowed location with --location.')
    print('Active Azure for Students subscription. Spending protection is on.')


def build_image(registry, tag, local):
    with tempfile.TemporaryDirectory(prefix='tw-build-') as workspace:
        build = Path(workspace)
        subprocess.run(['git','archive','-o', str(build / 'input.tar'), 'HEAD', '--', *CONTEXT],
                       cwd=ROOT, check=True)
        import tarfile
        with tarfile.open(build / 'input.tar') as archive:
            archive.extractall(build / 'app', filter='data')
        path = str(build / 'app')
        image = f'transferworth:{tag}'
        if local:
            server = az('acr','show','-g',RG,'-n',registry)['loginServer']
            ref = f'{server}/{image}'
            subprocess.run(['docker','build','--platform','linux/amd64','-f','deploy/Dockerfile',
                            '-t',ref,'.'], cwd=path, check=True)
            az('acr','login','-n',registry,quiet=True)
            subprocess.run(['docker','push',ref],check=True)
        else:
            az('acr','build','-r',registry,'-g',RG,'-t',image,'-f','deploy/Dockerfile',
               '--no-logs',path,quiet=True)


def deploy(location, local):
    runtime = json.loads((STATE / 'runtime.json').read_text(encoding='utf-8'))
    url = urlsplit(runtime['DATABASE_URL'])
    if (url.username != 'transferworth_app' or not url.hostname.endswith('.neon.tech')
            or 'sslmode=verify-full' not in url.query or len(runtime['JWT_SECRET']) < 32):
        raise RuntimeError('Expected a limited PostgreSQL role, verified TLS, and private JWT secret.')
    tag = subprocess.check_output(['git','rev-parse','--short=12','HEAD'], cwd=ROOT, text=True).strip()
    if az('group','exists','-n',RG):
        current = az('group','show','-n',RG)
        if (current.get('tags') or {}).get('project') != RG or current['location'] != location:
            raise RuntimeError('Refusing to use a different project or region.')
    else:
        az('group','create','-n',RG,'-l',location,'--tags','project='+RG,quiet=True)
    for provider in ['Microsoft.App','Microsoft.ContainerRegistry','Microsoft.ManagedIdentity']:
        az('provider','register','--namespace',provider,'--wait',quiet=True)
    print('Provisioning the registry, pull identity and consumption environment.',flush=True)
    base = az('deployment','group','create','-g',RG,'-n','tw-base','--template-file',str(APP/'base.bicep'))
    registry = base['properties']['outputs']['registryName']['value']
    print('Building the Linux-qualified image from',tag,flush=True)
    build_image(registry, tag, local)
    # Secure ARM parameters never appear in shell arguments, command output or image layers.
    params = {'databaseUrl': {'value': runtime['DATABASE_URL']},
              'jwtSecret': {'value': runtime['JWT_SECRET']}, 'tag': {'value': tag}}
    with tempfile.TemporaryDirectory(dir=STATE) as directory:
        path = Path(directory) / 'parameters.json'
        path.write_text(json.dumps(params), encoding='utf-8')
        result = az('deployment','group','create','-g',RG,'-n','tw-app','--template-file',
                    str(APP/'app.bicep'),'--parameters','@'+str(path))
    print('Azure endpoint:', result['properties']['outputs']['url']['value'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--location', default='southeastasia')
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--local-build', action='store_true')
    args = parser.parse_args()
    if not re.fullmatch('[a-z0-9]+', args.location):
        parser.error('Use a short Azure region id')
    if CLI.exists():
        os.environ['AZURE_CONFIG_DIR'] = str(STATE)
    preflight(args.location)
    if args.apply:
        deploy(args.location, args.local_build)


if __name__ == '__main__':
    main()
