"""Три годовых бюджета2027 в разных стадиях, без исполнения и сброса БД."""
import argparse
import hashlib
import json
import os
import sqlite3
import sys
from datetime import date, datetime, timezone as tz
from decimal import Decimal as D
from pathlib import Path
from unittest.mock import patch

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--database',required=True)
args=parser.parse_args()
root=Path(__file__).resolve().parents[1]
db=Path(args.database).resolve()
if not db.is_file() or root/'local' not in db.parents:
    parser.error('Укажите существующую демобазу внутри local проекта.')
evidence=root/'local/context/demo-annual-2027-001'
evidence.mkdir(parents=True,exist_ok=True)
backup=evidence/('before-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.sqlite3')
with sqlite3.connect(db) as src,sqlite3.connect(backup) as dst:src.backup(dst)
print('BACKUP '+str(backup),flush=True)
sys.path.insert(0,str(root/'backend'))
os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
os.environ.setdefault('DJANGO_SECRET_KEY','local-annual-fixtures-only')
import django
from django.conf import settings
settings.DATABASES['default']['NAME']=db
django.setup()
from django.db import transaction
from core.models import (Request,RequestEvent,AppUser,Employee,Department,Resource,
                         Allocation,ResourceBalance,ResourceOperation,VirtualMachine,AnnualReserve)
from core.services.requests import save_request
from core.services.workflow import apply_workflow

actors={key:AppUser.objects.get(username='workspace-demo-'+key) for key in ('reviewer','approver','executor')}
def signature():
    return {'requests2026':list(Request.objects.filter(year=2026).values()),
      'events2026':list(RequestEvent.objects.filter(request__year=2026).values()),
      'operations':list(ResourceOperation.objects.values()),'allocations':list(Allocation.objects.values()),
      'pools':list(ResourceBalance.objects.values()),'vm':list(VirtualMachine.objects.values()),'reserve':list(AnnualReserve.objects.values())}
def action(entry,verb,**extra):
    entry.refresh_from_db()
    actor=actors['approver' if verb in ('approve_item','approve') else 'reviewer']
    return apply_workflow(actor,entry.pk,dict(action=verb,version=entry.version,
        revision=entry.events.latest('pk').pk,comment='План2027: '+entry.title,**extra))

specs=[
 ('Финансовый департамент','Оцифровка договоров и рабочие места финансовой команды','Проверка состава бюджета: офисное ПО, гарнитуры для переговоров и нейрошлюз для подготовки отчётности.','on_review',2),
 ('Дирекция заказных разработок','Проект Север — инструменты команды разработки','Годовой набор офисных лицензий и средств коммуникации для проектной команды; ДИТ проверил цены, требуется решение ИТ-директора.','on_approval',3),
 ('Дирекция ИТ','Обновление инструментов службы поддержки2027','Годовые потребности службы поддержки согласованы: рабочее ПО, гарнитуры для консультаций и доступ к нейрошлюзу.','approved',4),
]
resources=[(Resource.objects.get(name='Демо: Гарнитура проводная'),D('4200')),
           (Resource.objects.get(name='Демо: Р7-Офис'),D('18000')),
           (Resource.objects.get(name='Демо: лицензия Нейрошлюза'),D('1500'))]
before=signature()
created=[]
entries=[]
with transaction.atomic(),patch('django.utils.timezone.localdate',return_value=date(2026,10,20)),patch('django.utils.timezone.now',return_value=datetime(2026,10,20,10,tzinfo=tz.utc)):
    for dept_name,title,reason,target,qty in specs:
        dept=Department.objects.get(name=dept_name)
        key='demoannual2027:'+hashlib.sha256(f'{dept.pk}|{title}'.encode()).hexdigest()
        entry=Request.objects.filter(events__after_data__seed_key=key).first()
        if entry is None:
            collision=Request.objects.filter(department=dept,year=2027,title=title)
            if collision.exists():raise RuntimeError('Совпадающий заголовок без seed_key: требуется ручная сверка.')
            author=AppUser.objects.filter(department=dept,roles__code='applicant').order_by('pk').first()
            contact=Employee.objects.filter(department=dept,account=author).first()
            rows=[dict(resource=res,quantity=D(qty+(1 if i==1 else 0)),basis='total') for i,(res,rate) in enumerate(resources)]
            entry=save_request(author,dict(action='submit',kind='annual',year=2027,title=title,
                reason=reason,contact=contact or '',desired_date=date(2027,3,1)),rows)
            for name,actor in actors.items():setattr(entry,name,actor)
            entry.save(update_fields=list(actors))
            for item in entry.items.all():
                for component in item.components.all():
                    rate=next(rate for res,rate in resources if res.pk==component.resource_id)
                    action(entry,'estimate',component=component.pk,rate=rate,period='year',
                        source='Синтетическая годовая бюджетная оценка2027, не тариф заказчика')
            if target!='on_review':action(entry,'review')
            if target=='on_approval':
                action(entry,'approve_item',item=entry.items.order_by('pk').first().pk)
            if target=='approved':
                for item in entry.items.all():action(entry,'approve_item',item=item.pk)
                action(entry,'approve')
            first=entry.events.order_by('pk').first()
            first.after_data={**first.after_data,'seed_key':key}
            first.save(update_fields=['after_data'])
            created.append(entry.pk)
        entry.refresh_from_db()
        assert entry.kind=='annual' and entry.year==2027 and entry.status==target,(entry.pk,entry.status,target)
        entries.append(entry)
    assert before==signature(),'Изменились данные2026/физические остатки/резерв'
    assert len({e.department_id for e in entries})==3
    assert not Request.objects.filter(year=2027).exclude(kind='annual').exists()
result=dict(database=str(db),backup=str(backup),created_ids=created,requests_total=Request.objects.count(),
    requests2026=Request.objects.filter(year=2026).count(),operations=ResourceOperation.objects.count(),preserved_signature=True,
    scenarios=[dict(id=e.pk,title=e.title,department=e.department.name,status=e.status,
       amount=str(sum((c.provided_estimate_amount or D(0) for i in e.items.all() for c in i.components.all()),D(0))),
       currency='RUB',period='year',events=e.events.count()) for e in entries])
(evidence/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(result,ensure_ascii=True))
