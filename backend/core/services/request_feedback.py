from collections import defaultdict
from operator import attrgetter

from core.models import RequestAction


def item_decisions(entry, events=None):
    """Решения активной версии; при переподаче наследуем только одобрения."""
    events = (
        entry.events.order_by("pk")
        if events is None
        else sorted(events, key=attrgetter("pk"))
    )
    decisions = {}
    version = None
    for event in events:
        event_version = event.after_data.get("version")
        if event.action == RequestAction.SUBMITTED:
            decisions = {
                new_id: decisions[old_id]
                for new_id, old_id in prior_items(event)
                if old_id in decisions
                and decisions[old_id].action == RequestAction.ITEM_APPROVED
            }
            version = event_version
        elif event.action in (RequestAction.ITEM_APPROVED, RequestAction.ITEM_REJECTED):
            if event_version == entry.version or event_version == version:
                decisions[event.item_id] = event
    return decisions


def prior_items(submission):
    return (
        (int(new_id), old_id)
        for new_id, old_id in submission.after_data.get("prior_items", {}).items()
    )


def position_identity(machine, metadata, resources):
    if machine is not None:
        return "vm", machine.pk
    if name := metadata.get("vm_name"):
        return "new_vm", name
    return "resources", tuple(sorted(resources))


def _legacy_items(entry, versions):
    by_version = defaultdict(lambda: defaultdict(list))
    for item in (
        entry.items.filter(submission_version__in=versions)
        .select_related("virtual_machine")
        .prefetch_related("components")
    ):
        identity = position_identity(
            item.virtual_machine,
            item.form_data,
            [component.resource_id for component in item.components.all()],
        )
        by_version[item.submission_version][identity].append(item.pk)
    return by_version


def position_feedback(entry, events):
    legacy_versions = {
        event.after_data["version"]
        for event in events
        if event.action == RequestAction.SUBMITTED
        and "prior_items" not in event.after_data
        and (event.after_data.get("version") or 0) > 1
    }
    legacy = (
        _legacy_items(
            entry, legacy_versions | {version - 1 for version in legacy_versions}
        )
        if legacy_versions
        else {}
    )
    feedback = defaultdict(list)
    excluded = set()
    for event in sorted(events, key=attrgetter("pk")):
        if event.action == RequestAction.SUBMITTED:
            version = event.after_data.get("version")
            links = prior_items(event)
            if version in legacy_versions:
                previous = legacy[version - 1]
                links = (
                    (new_ids[0], previous[identity][0])
                    for identity, new_ids in legacy[version].items()
                    if len(new_ids) == len(previous.get(identity, ())) == 1
                )
            for new_id, old_id in links:
                if old_id in excluded:
                    continue
                feedback[new_id].extend(feedback.get(old_id, ()))
        elif event.action == RequestAction.ITEM_EXCLUDED:
            excluded.add(event.item_id)
        elif (
            event.item_id
            and event.comment
            and event.action in (RequestAction.ITEM_NOTE, RequestAction.ITEM_REJECTED)
        ):
            feedback[event.item_id].append(event)
    return feedback
