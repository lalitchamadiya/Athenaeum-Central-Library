from .models import AuditLog


def log_audit(actor, action: str, entity_type: str = "", entity_id="", details: str = ""):
    """Safely record an audit log entry."""
    return AuditLog.objects.create(
        actor=actor if (actor and getattr(actor, "is_authenticated", False)) else None,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id != "" else "",
        details=details[:1000],
    )
