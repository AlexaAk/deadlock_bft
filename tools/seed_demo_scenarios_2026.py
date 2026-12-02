"""Добавить исторические синтетические сценарии без сброса существующей БД."""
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

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--database', required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
db = Path(args.database).resolve()
if not db.is_file() or root / 'local' not in db.parents:
    parser.error('Нужна существующая синтетическая SQLite внутри local проекта.')
evidence = root / 'local/context/demo-scenarios-2026-001'
evidence.mkdir(parents=True, exist_ok=True)
backup = evidence / ('before-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.sqlite3')
with sqlite3.connect(db) as source, sqlite3.connect(backup) as dest:
    source.backup(dest)
print('BACKUP ' + str(backup), flush=True)
sys.path.insert(0, str(root / 'backend'))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
os.environ.setdefault('DJANGO_SECRET_KEY', 'local-synthetic-fixtures-only')
import django
from django.conf import settings
settings.DATABASES['default']['NAME'] = db
django.setup()
from django.db import transaction
from core.models import (Allocation, AppUser, Department, Employee, Request, Resource,
                         ResourceBalance, ResourceOperation, StateImport)
from core.services.requests import save_request
from core.services.workflow import apply_workflow

legacy_prefix = '[Сценарии2026] '
actors = {key: AppUser.objects.get(username='workspace-demo-' + value) for key, value in
          [('reviewer','reviewer'),('approver','approver'),('executor','executor')]}
created = []

def action(entry, verb, **extra):
    actor = entry.author if verb in ('request_cancel','close') else actors[
        'approver' if verb in ('approve_item','approve') else
        'executor' if verb in ('start','fulfill') else 'reviewer']
    entry.refresh_from_db()
    return apply_workflow(actor, entry.pk, dict(action=verb, version=entry.version,
        revision=entry.events.latest('pk').pk, comment='Синтетический сценарий: ' + entry.title, **extra))

def row(resource, qty, **extra):
    return dict(resource=resource, quantity=D(qty), basis='additional', **extra)

def make(dept, title, reason, kind, rows, end='approved', when=date(2026,6,15)):
    seed_key = 'demo2026:' + hashlib.sha256(f'{dept.pk}|{kind}|2026|{title}'.encode()).hexdigest()
    existing = Request.objects.filter(events__after_data__seed_key=seed_key).first()
    if existing is None:
        existing = Request.objects.filter(title__in=(title,legacy_prefix+title), department=dept, year=2026,kind=kind).first()
    if existing:
        return existing
    author = AppUser.objects.filter(department=dept, roles__code='applicant').order_by('pk').first()
    if not author:
        raise RuntimeError('Нет автора-заявителя отдела '+dept.name)
    contact = Employee.objects.filter(department=dept, account=author).first()
    # Исторический clock только для fixture: annual2026 подан осенью2025.
    stamp = datetime(when.year, when.month, when.day, 10, tzinfo=tz.utc)
    with patch('django.utils.timezone.localdate', return_value=when), patch('django.utils.timezone.now', return_value=stamp):
        entry = save_request(author, dict(action='submit', kind=kind, year=2026,
            contact=contact or '', title=title, reason=reason,
            desired_date=date(2026,9,1) if kind=='annual' else when), rows)
        for key, actor in actors.items():
            setattr(entry,key,actor)
        entry.save(update_fields=list(actors))
        if end=='cancelled':
            action(entry,'request_cancel'); action(entry,'cancel')
        else:
            if kind != 'release':
                for item in entry.items.all():
                    for component in item.components.all():
                        if component.provided_estimate_amount is None:
                            action(entry,'estimate',component=component.pk,rate=D('1500'),period='year',source='Синтетическая оценка сценария')
            action(entry,'review')
            entry.refresh_from_db()
            if entry.status=='on_approval':
                for item in entry.items.all(): action(entry,'approve_item',item=item.pk)
                action(entry,'approve')
            if end=='closed':
                action(entry,'start'); action(entry,'fulfill')
                if kind!='release': action(entry,'close')
        entry.refresh_from_db()
        event=entry.events.order_by('pk').first()
        event.after_data={**event.after_data,'seed_key':seed_key}
        event.save(update_fields=['after_data'])
        created.append(entry.pk)
        return entry

before = dict(requests=Request.objects.count(), operations=ResourceOperation.objects.count())
with transaction.atomic():
    departments = list(Department.objects.order_by('pk'))
    headset = Resource.objects.get(name='Демо: Гарнитура проводная')
    software = Resource.objects.get(name='Демо: Р7-Офис')
    license = Resource.objects.get(name='Демо: лицензия Нейрошлюза')
    # Отдельный синтетический вариант оргтехники для запрошенного примера.
    parent = Resource.objects.get(name='Демо: Оргтехника')
    scanner, _ = Resource.objects.get_or_create(name='Демо: Сканер проектных документов',
        defaults=dict(parent=parent,category=parent.category,unit='шт.',check_free_balance=False,release_allowed=False,cost_method='manual'))
    initial = StateImport.objects.get(source_batch_key='workspace-demo-initial')
    for dept in departments:
        for resource in (scanner, headset, software, license):
            Allocation.objects.get_or_create(department=dept,resource=resource,defaults=dict(quantity=0,state_import=initial))
    plans = []
    for index, dept in enumerate(departments,1):
        plans.append(make(dept,'Осенний бюджет 2026 — '+dept.name,
            'Рабочие места команды на2026: гарнитуры для созвонов, офисное ПО и доступ к нейрошлюзу; синтетический план.',
            'annual',[dict(row(headset,index+1),basis='total'),dict(row(software,index+2),basis='total'),dict(row(license,index+1),basis='total')],when=date(2025,10,15)))
    cancelled = make(departments[0],'Резервная закупка для переезда — отменена',
        'Переезд в дополнительный офис отменён; второй бюджет не требуется.', 'annual',
        [dict(row(headset,10),basis='total')],end='cancelled',when=date(2025,10,20))
    it = Department.objects.get(name='Дирекция ИТ')
    dev = Department.objects.get(name='Дирекция заказных разработок')
    p1=make(it,'Подготовка выездного проектного семинара',
        'Команда готовит выездной семинар: две гарнитуры для онлайн-участников, сканер для подписанных документов и две лицензии офисного ПО.',
        'operational',[row(headset,2),row(scanner,1),row(software,2)],end='closed',when=date(2026,6,15))
    resources=[Resource.objects.get(form_role=role) for role in ('vm_cpu','vm_ram','vm_hdd')]
    vmrow=dict(resource=resources[0],components=[row(r,q) for r,q in zip(resources,(2,4,40))],form_data={'vm_name':'project-atlas-2026'})
    p2=make(dev,'Новый проект Атлас — тестовая ВМ',
        'После завершения пилота начинается проект Атлас; разработчикам нужен отдельный стенд2vCPU/4ГБRAM/40ГБHDD.',
        'operational',[vmrow],end='closed',when=date(2026,7,10))
    from core.models import VirtualMachine
    machine=VirtualMachine.objects.get(department=dev,name='app-01')
    release_row=dict(resource=resources[0],virtual_machine=machine,components=[row(r,q) for r,q in zip(resources,(2,4,40))])
    r1=make(dev,'Пилот завершён — освободить app-01',
        'Пилот завершён, данные перенесены в архив. Освобождаем машину целиком: итог0/0/0.',
        'release',[release_row],end='closed',when=date(2026,7,5))
    r2=make(dev,'Стенд Атлас после приёмки — уменьшить ресурсы',
        'Приёмочные испытания завершены. Оставить сервису1vCPU/2ГБRAM/20ГБHDD вместо2/4/40.',
        'release',[dict(resource=resources[0],virtual_machine=VirtualMachine.objects.get(department=dev,name='project-atlas-2026'),
          components=[row(r,q) for r,q in zip(resources,(1,2,20))])],end='approved',when=date(2026,11,20))
    selected=plans+[cancelled,p1,p2,r1,r2]
    report=[dict(id=e.pk,title=e.title,department=e.department.name,kind=e.kind,status=e.status,
        year=e.year,events=e.events.count(),amount=str(sum((c.provided_estimate_amount or D(0) for i in e.items.all() for c in i.components.all()),D(0)))) for e in selected]
    assert len(plans)==len(departments) and all(e.status=='approved' for e in plans)
    assert cancelled.status=='cancelled'
    assert p1.status==p2.status==r1.status=='closed'
    assert not Allocation.objects.filter(quantity__lt=0).exists()
    assert not ResourceBalance.objects.filter(quantity__lt=0).exists()
    after=dict(requests=Request.objects.count(),operations=ResourceOperation.objects.count())
result=dict(database=str(db),backup=str(backup),created_ids=created,before=before,after=after,scenarios=report)
(evidence/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(result,ensure_ascii=True))
