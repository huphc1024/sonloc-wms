"""Calendar rules shared by the operator console and managed tenant API."""

from datetime import date, datetime
import json
from zoneinfo import ZoneInfo


def subscription_today():
    return datetime.now(ZoneInfo("Asia/Bangkok")).date()


def subscription_lifecycle(renewal_date, grace_days, ended, today):
    days_until_renewal = (date.fromisoformat(renewal_date) - today).days
    if ended:
        state = "ended"
    elif grace_days is not None and days_until_renewal < -grace_days:
        state = "read_only"
    elif days_until_renewal < 0:
        state = "grace" if grace_days is not None else "overdue"
    elif days_until_renewal <= 7:
        state = "renewal_due"
    else:
        state = "active"
    return state


def parse_subscription_policy(value):
    try:
        policy = json.loads(value)
        renewal_date = policy["renewal_date"]
        grace_days = policy["grace_days"]
        ended = policy["service_ended"]
        date.fromisoformat(renewal_date)
        if grace_days is not None and (type(grace_days) is not int or not 0 <= grace_days <= 90):
            raise ValueError
        if type(ended) is not bool:
            raise ValueError
        return renewal_date, grace_days, ended
    except (KeyError, TypeError, ValueError):
        raise RuntimeError("Invalid WMS_SUBSCRIPTION_POLICY.") from None
