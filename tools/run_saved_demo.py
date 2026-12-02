"""Запустить существующую демобазу без migrate/seed/сброса паролей."""
import argparse
import os
import sys
from pathlib import Path
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--database',required=True)
parser.add_argument('--port',type=int,default=8002)
args=parser.parse_args()
root=Path(__file__).resolve().parents[1]
db=Path(args.database).resolve()
if not db.is_file() or root/'local' not in db.parents:
    parser.error('Нужна существующая база внутри local проекта.')
sys.path.insert(0,str(root/'backend'))
os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
os.environ.setdefault('DJANGO_DEBUG','1')
if not os.environ.get('DJANGO_SECRET_KEY'):
    from django.core.management.utils import get_random_secret_key
    os.environ['DJANGO_SECRET_KEY']=get_random_secret_key()
import django
from django.conf import settings
settings.DATABASES['default']['NAME']=db
django.setup()
from django.core.management import call_command
print('Existing database: '+str(db),flush=True)
call_command('runserver',f'127.0.0.1:{args.port}',use_reloader=False)
