import enum


class Channel(str, enum.Enum):
    email = "email"
    sms = "sms"
    push = "push"


class Priority(str, enum.Enum):
    critical = "critical"
    high = "high"
    normal = "normal"
    low = "low"


PRIORITY_RANK = {
    Priority.critical: 0,
    Priority.high: 1,
    Priority.normal: 2,
    Priority.low: 3,
}


class NotificationStatus(str, enum.Enum):
    pending = "pending"
    sent = "sent"
    delivered = "delivered"
    failed = "failed"
    skipped = "skipped"
