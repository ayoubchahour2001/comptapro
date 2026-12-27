import datetime
import decimal

from django.forms.models import model_to_dict

from .models import AuditLog

SENSITIVE_FIELDS = {"password"}


def _jsonable(value):
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    if isinstance(value, decimal.Decimal):
        return str(value)
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if hasattr(value, "pk"):
        return value.pk
    return value


def snapshot(instance, fields=None):
    """Instantané JSON d'un objet (sans champs sensibles)."""
    data = model_to_dict(instance, fields=fields)
    return {k: _jsonable(v) for k, v in data.items() if k not in SENSITIVE_FIELDS}


def diff(old, new):
    """Ne garde que les champs modifiés : (anciennes valeurs, nouvelles valeurs)."""
    keys = {k for k in set(old) | set(new) if old.get(k) != new.get(k)}
    return {k: old.get(k) for k in keys}, {k: new.get(k) for k in keys}


def client_ip(request):
    if request is None:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def log_action(*, request=None, user=None, company=None, action, instance=None,
               old=None, new=None, reason="", object_repr=None):
    user = user or (request.user if request is not None and request.user.is_authenticated else None)
    return AuditLog.objects.create(
        user=user,
        username=getattr(user, "username", "") or "",
        company=company,
        action=action,
        object_type=instance._meta.model_name if instance is not None else "",
        object_id=str(instance.pk) if instance is not None and instance.pk else "",
        object_repr=(object_repr or (str(instance) if instance is not None else ""))[:255],
        old_values=old,
        new_values=new,
        reason=reason or "",
        ip_address=client_ip(request),
    )
