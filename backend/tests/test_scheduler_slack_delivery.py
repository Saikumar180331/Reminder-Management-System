import json
import os
import unittest
from datetime import date, datetime, time, timedelta, timezone
from unittest.mock import patch
from zoneinfo import ZoneInfo


TEST_ENV = {
    "APP_ENV": "development",
    "FLASK_DEBUG": "false",
    "SECRET_KEY": "test-only-secret-key-with-at-least-32-bytes",
    "MYSQL_HOST": "127.0.0.1",
    "MYSQL_PORT": "3306",
    "MYSQL_DATABASE": "reminder_management_test",
    "MYSQL_USER": "test_user",
    "MYSQL_PASSWORD": "test_password",
    "CORS_ORIGINS": "http://127.0.0.1:5173",
}
os.environ.update(TEST_ENV)

import models.scheduler_model as scheduler_model


class FakeCursor:
    def __init__(
        self,
        *,
        stop_all=False,
        existing=None,
        attempts=0,
        retry_candidates=None,
        completed_today=0,
        stale_pending=None,
        latest_item_states=None,
        app_email_enabled=0,
    ):
        self.stop_all = stop_all
        self.app_email_enabled = app_email_enabled
        self.retry_candidates = retry_candidates or []
        self.completed_today = completed_today
        self.stale_pending = stale_pending or []
        self.latest_item_states = latest_item_states or {}
        if existing is None and self.stale_pending:
            pending = self.stale_pending[0]
            existing = {
                "id": pending.get("reminder_log_id", 42),
                "item_record_id": pending.get("item_record_id", 11),
                "reminder_rule_id": pending.get("reminder_rule_id", 3),
                "renewal_cycle_id": pending.get("renewal_cycle_id", "cycle-1"),
                "status": "pending",
                "retry_count": pending.get("retry_count", 0),
                "timezone_snapshot": pending["timezone_snapshot"],
            }
        self.existing = existing
        self.result = None
        self.rowcount = 1
        self.lastrowid = 0
        self.records_created = []
        self.run_records = []
        self.recovered_run_updates = []
        self.queries = []
        self.attempt_records = list((existing or {}).get("attempt_records", []))
        self.activity_records = []
        for pending in self.stale_pending:
            self.run_records.append({
                "id": pending["scheduler_run_id"],
                "run_type": "automatic",
                "timezone_snapshot": pending["run_timezone_snapshot"],
                "status": pending["run_status"],
            })

    def execute(self, query, params=()):
        sql = " ".join(query.lower().split())
        self.queries.append(sql)
        self.rowcount = 1
        if "from reminder_log as rl" in sql and "rl.status = 'retrying'" in sql:
            self.result = self.retry_candidates
        elif (
            "from items as i" in sql
            and "where i.id = %s" in sql
            and "expiry_schedule_changed_timestamp" in sql
        ):
            self.result = self.latest_item_states.get(
                params[0],
                {
                    "expiry_date": datetime(2099, 1, 1),
                    "created_at_timestamp": 0,
                    "expiry_schedule_changed_timestamp": None,
                },
            )
        elif (
            "from reminder_log as rl" in sql
            and "latest.id as attempt_id" in sql
            and "scheduler_runs as sr" in sql
        ):
            stale = []
            for pending in self.stale_pending:
                stale.append({
                    "reminder_log_id": pending.get("reminder_log_id", 42),
                    "reminder_rule_id": pending.get("reminder_rule_id", 3),
                    "scheduler_run_id": pending["scheduler_run_id"],
                    "retry_count": pending.get("retry_count", 0),
                    "timezone_snapshot": pending["timezone_snapshot"],
                    "scheduled_date": pending.get(
                        "scheduled_date",
                        date(2026, 12, 1),
                    ),
                    "scheduled_time": pending.get(
                        "scheduled_time",
                        time(9, 0),
                    ),
                    "attempt_id": pending.get("attempt_id", 920),
                    "attempt_number": pending.get("attempt_number", 1),
                    "attempted_at": pending["attempted_at"],
                    "run_timezone_snapshot": pending["run_timezone_snapshot"],
                })
            for record in self.records_created:
                latest_attempt = next((
                    attempt for attempt in reversed(self.attempt_records)
                    if attempt.get("reminder_log_id") == record["id"]
                ), None)
                run = next((
                    candidate for candidate in self.run_records
                    if candidate["id"] == record.get("scheduler_run_id")
                ), None)
                if (
                    record.get("status") == "pending"
                    and latest_attempt
                    and latest_attempt.get("status") == "pending"
                    and run
                    and run.get("run_type") == "automatic"
                    and run.get("status") == "running"
                ):
                    stale.append({
                        "reminder_log_id": record["id"],
                        "reminder_rule_id": record.get(
                            "reminder_rule_id",
                            3,
                        ),
                        "scheduler_run_id": record["scheduler_run_id"],
                        "retry_count": record.get("retry_count", 0),
                        "timezone_snapshot": record["timezone_snapshot"],
                        "scheduled_date": record.get("scheduled_date"),
                        "scheduled_time": record.get("scheduled_time"),
                        "attempt_id": latest_attempt["id"],
                        "attempt_number": latest_attempt["attempt_number"],
                        "attempted_at": latest_attempt["attempted_at"],
                        "run_timezone_snapshot": run["timezone_snapshot"],
                    })
            self.result = stale
        elif (
            "from reminder_log as rl" in sql
            and "rl.item_record_id in (" in sql
            and "rl.reminder_rule_id in (" in sql
        ):
            item_id_count = sql.split(
                "rl.item_record_id in (", 1
            )[1].split(")", 1)[0].count("%s")
            item_ids = set(params[:item_id_count])
            rule_ids = set(params[item_id_count:])
            channel = "email" if "rl.channel = 'email'" in sql else "slack"
            rows = [self.existing] if (
                self.existing
                and self.existing.get("channel", "slack") == channel
            ) else []
            rows += [
                row for row in self.records_created
                if row.get("channel") == channel
            ]
            self.result = [
                {
                    "id": row.get("id"),
                    "item_record_id": row.get("item_record_id", 11),
                    "reminder_rule_id": row.get("reminder_rule_id", 3),
                    "renewal_cycle_id": row.get("renewal_cycle_id"),
                    "scheduled_date": (
                        row.get("scheduled_date")
                        or date(2026, 12, 1)
                    ),
                    "rule_code": row.get("rule_code"),
                    "status": row.get("status"),
                    "error_message": row.get("error_message"),
                    "retry_count": row.get("retry_count", 0),
                    "attempt_count": len([
                        attempt for attempt in self.attempt_records
                        if attempt.get("reminder_log_id") == row.get("id")
                    ]),
                }
                for row in rows
                if row.get("item_record_id", 11) in item_ids
                and row.get("reminder_rule_id", 3) in rule_ids
            ]
        elif (
            "select rl.id, rl.status" in sql
            and "from reminder_log as rl" in sql
            and "rl.item_record_id = %s" in sql
        ):
            channel = "email" if "rl.channel = 'email'" in sql else "slack"
            scheduled_date = (
                params[3]
                if "and rl.scheduled_date = %s" in sql
                else None
            )
            record = self._find_matching_record(
                params[0],
                params[1],
                params[2],
                channel=channel,
                scheduled_date=scheduled_date,
            )
            if record is None:
                self.result = None
            else:
                self.result = {
                    "id": record["id"],
                    "status": record.get("status"),
                    "error_message": record.get("error_message"),
                    "retry_count": record.get("retry_count", 0),
                    "attempt_count": len([
                        attempt for attempt in self.attempt_records
                        if attempt.get("reminder_log_id") == record["id"]
                    ]),
                }
        elif (
            "update reminder_log_attempts" in sql
            and "set attempted_at = %s" in sql
        ):
            attempt = next(
                row for row in self.attempt_records
                if row.get("reminder_log_id") == params[4]
                and row.get("attempt_number") == params[5]
            )
            attempt.update({
                "attempted_at": params[0],
                "status": params[1],
                "error_message": params[2],
                "provider_message_id": params[3],
            })
        elif "update reminder_log_attempts" in sql and "where id = %s" in sql:
            attempt = next(
                row for row in self.attempt_records
                if row.get("id") == params[1]
            )
            attempt.update({
                "status": (
                    "skipped"
                    if "set status = 'skipped'" in sql
                    else "failed"
                ),
                "error_message": params[0],
            })
        elif "insert into reminder_log_attempts" in sql:
            if len(params) == 3:
                attempt = {
                    "id": 920 + len(self.attempt_records),
                    "reminder_log_id": params[0],
                    "attempt_number": params[1],
                    "attempted_at": params[2],
                    "status": "pending",
                    "error_message": None,
                    "provider_message_id": None,
                }
            else:
                attempt = {
                    "reminder_log_id": params[0],
                    "attempt_number": params[1],
                    "attempted_at": params[2],
                    "status": params[3],
                    "error_message": params[4],
                    "provider_message_id": params[5],
                }
            self.attempt_records.append(attempt)
        elif "update reminder_log" in sql and "retry_count = greatest" in sql:
            record = self._find_record(params[2])
            record.update({
                "status": "failed",
                "retry_count": params[0],
                "error_message": params[1],
            })
        elif (
            "update reminder_log" in sql
            and "where id = %s and status = 'retrying'" in sql
            and ("status = 'failed'" in sql or "status = 'skipped'" in sql)
        ):
            record = self._find_record(params[1])
            record.update({
                "status": "skipped" if "status = 'skipped'" in sql else "failed",
                "error_message": params[0],
            })
        elif (
            "update reminder_log" in sql
            and "status = 'pending'" in sql
            and "status = 'retrying'" in sql
        ):
            record_id = params[1] if "recipient_snapshot = %s" not in sql else params[2]
            record = self._find_record(record_id)
            if "recipient_snapshot = %s" in sql:
                record["recipient_snapshot"] = params[1]
            record.update({"status": "pending", "scheduler_run_id": params[0]})
        elif (
            "update reminder_log" in sql
            and "status = 'pending'" in sql
            and "status in ('scheduled', 'skipped')" in sql
        ):
            record = self._find_record(params[-1])
            record.update({
                "status": "pending",
                "scheduler_run_id": params[0],
                "employee_id": params[1],
                "recipient_id": params[2],
                "scheduled_date": params[3],
                "scheduled_time": params[4],
                "timezone_snapshot": params[5],
                "retry_count": params[6],
                "recipient_snapshot": params[7],
                "message_snapshot": params[8],
            })
        elif (
            "update reminder_log" in sql
            and "set scheduler_run_id = coalesce(%s" in sql
        ):
            record = self._find_record(params[-2])
            record.update({
                "scheduler_run_id": params[0] or record.get("scheduler_run_id"),
                "status": params[1],
                "error_message": params[2],
            })
        elif (
            "update reminder_log" in sql
            and "set status = 'skipped'" in sql
            and "where id = %s" in sql
        ):
            record = self._find_record(params[1])
            record.update({
                "status": "skipped",
                "error_message": params[0],
            })
        elif "update reminder_log" in sql and "set status = %s" in sql:
            if "sent_at = %s" in sql:
                record = self._find_record(params[-1])
                if record.get("channel") == "email":
                    record.update({
                        "status": params[0],
                        "sent_at": params[1],
                        "delivered_at": None,
                        "retry_count": params[2],
                        "error_message": params[3],
                        "recipient_snapshot": params[4],
                        "message_snapshot": params[5],
                    })
                else:
                    record.update({
                        "status": params[0],
                        "sent_at": params[1],
                        "delivered_at": params[2],
                        "retry_count": params[3],
                        "error_message": params[4],
                        "recipient_snapshot": params[5],
                        "message_snapshot": params[6],
                    })
            elif "error_message = %s" in sql and "where id = %s" in sql:
                record = self._find_record(params[-1])
                record.update({
                    "scheduler_run_id": params[0],
                    "status": params[1],
                    "error_message": params[2],
                })
        elif "insert into reminder_log (" in sql:
            self.lastrowid = 101 + len(self.records_created)
            channel = "email" if "'email'" in sql else "slack"
            if "'pending', 0, null" in sql:
                record = {
                    "id": self.lastrowid,
                    "scheduler_run_id": params[0],
                    "item_record_id": params[1],
                    "employee_id": params[2],
                    "recipient_id": params[3],
                    "reminder_rule_id": params[4],
                    "channel": channel,
                    "renewal_cycle_id": params[5],
                    "scheduled_date": params[6],
                    "scheduled_time": params[7],
                    "timezone_snapshot": params[8],
                    "status": "pending",
                    "retry_count": 0,
                    "error_message": None,
                    "recipient_snapshot": params[9],
                    "message_snapshot": params[10],
                }
            else:
                record = {
                    "id": self.lastrowid,
                    "scheduler_run_id": params[0],
                    "item_record_id": params[1],
                    "employee_id": params[2],
                    "recipient_id": params[3],
                    "reminder_rule_id": params[4],
                    "channel": channel,
                    "renewal_cycle_id": params[5],
                    "scheduled_date": params[6],
                    "scheduled_time": params[7],
                    "timezone_snapshot": params[8],
                    "status": params[9],
                    "retry_count": 0,
                    "error_message": params[10],
                    "recipient_snapshot": params[11],
                }
            self.records_created.append(record)
        elif "select enabled, stop_all_messages" in sql:
            self.result = {
                "enabled": 1,
                "stop_all_messages": self.stop_all,
                "execution_time": time(9, 0),
            }
        elif "select timezone, reminders_enabled, email_enabled" in sql:
            self.result = {
                "timezone": "America/New_York",
                "reminders_enabled": 1,
                "email_enabled": self.app_email_enabled,
            }
        elif "select timezone, reminders_enabled" in sql:
            self.result = {
                "timezone": "America/New_York",
                "reminders_enabled": 1,
            }
        elif "select count(*) as completed_today" in sql:
            self.result = {"completed_today": self.completed_today}
        elif "insert into scheduler_runs" in sql:
            self.lastrowid = 77 + len(self.run_records)
            run = {
                "id": self.lastrowid,
                "query": sql,
                "params": params,
                "status": "running",
            }
            if "items_checked, reminders_found" in sql:
                run.update({
                    "run_type": params[0],
                    "timezone_snapshot": params[2],
                    "items_checked": params[4],
                    "reminders_found": params[5],
                })
            self.run_records.append(run)
            self.result = None
        elif (
            "update scheduler_runs" in sql
            and "notifications_processed = notifications_processed + %s" in sql
        ):
            run = next(
                (
                    candidate
                    for candidate in self.run_records
                    if candidate["id"] == params[-1]
                ),
                None,
            )
            if run is not None:
                run["status"] = params[1]
                run["completed_at"] = params[0]
                run["notifications_processed"] = (
                    run.get("notifications_processed", 0) + params[2]
                )
                run["failed"] = run.get("failed", 0) + params[3]
                run["error_message"] = params[4]
            self.recovered_run_updates.append(params)
            self.result = None
        elif (
            "update scheduler_runs" in sql
            and "status = 'failed'" in sql
        ):
            run = next(
                (
                    candidate
                    for candidate in self.run_records
                    if candidate["id"] == params[-1]
                ),
                None,
            )
            if run is not None:
                run["status"] = "failed"
                run["completed_at"] = params[0]
                run["notifications_processed"] = params[1]
                run["failed"] = params[2]
                run["error_message"] = params[3]
            self.recovered_run_updates.append(params)
            self.result = None
        elif "update scheduler_runs" in sql:
            run = next((
                candidate for candidate in self.run_records
                if candidate["id"] == params[-1]
            ), None)
            if run is not None:
                run["status"] = params[1]
                run["completed_at"] = params[0]
                run["notifications_processed"] = params[4]
                run["succeeded"] = params[5]
                run["failed"] = params[6]
            self.result = None
        elif "insert into activity_logs" in sql:
            self.activity_records.append(params)
            self.result = None
        else:
            self.result = None

    def _find_record(self, reminder_id):
        if self.existing and self.existing["id"] == reminder_id:
            return self.existing
        for record in self.records_created:
            if record["id"] == reminder_id:
                return record
        raise AssertionError(f"Unknown reminder record {reminder_id}")

    def _find_matching_record(
        self,
        item_id,
        rule_id,
        cycle_id,
        channel="slack",
        scheduled_date=None,
    ):
        rows = ([self.existing] if self.existing else []) + self.records_created
        return next((
            row for row in rows
            if row.get("item_record_id", 11) == item_id
            and row.get("reminder_rule_id", 3) == rule_id
            and row.get("renewal_cycle_id") == cycle_id
            and row.get("channel", "slack") == channel
            and (
                scheduled_date is None
                or (row.get("scheduled_date") or date(2026, 12, 1))
                == scheduled_date
            )
        ), None)

    def fetchone(self):
        return self.result

    def fetchall(self):
        return self.result if self.result is not None else []

    def close(self):
        pass


class FakeConnection:
    def __init__(self, cursor):
        self.fake_cursor = cursor

    def cursor(self, dictionary=False):
        if not dictionary:
            raise AssertionError("Scheduler should use dictionary rows.")
        return self.fake_cursor

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


class UpcomingCursor:
    def __init__(self):
        self.result = None
        self.item_query = ""
        self.queries = []
        self.today = (
            datetime.now(ZoneInfo("America/New_York")).replace(tzinfo=None)
            + timedelta(days=1)
        )

    def execute(self, query, params=()):
        sql = " ".join(query.lower().split())
        self.queries.append(sql)
        if "select timezone, reminders_enabled" in sql:
            self.result = {
                "timezone": "America/New_York",
                "reminders_enabled": 1,
            }
        elif "from reminder_rules" in sql:
            self.result = canonical_reminder_rules()
        elif "from items as i" in sql:
            self.item_query = sql
            self.result = [{
                "item_record_id": 11,
                "item_id": "CERT-11",
                "item_name": "Certificate",
                "category": "License",
                "company_id": 3,
                "company_name": "Example Corporation",
                "employee_id": None,
                "expiry_date": self.today,
                "employee_name": None,
                "employee_email": None,
                "recipient_id": None,
                "recipient_status": None,
                "recipient_email_enabled": 0,
                "sms_enabled": 0,
                "slack_recipient_id": 8,
                "slack_recipient_status": "active",
                "slack_recipient_enabled": 1,
                "slack_channel": "C123",
                "stop_all_messages": 0,
                "app_email_enabled": 0,
                "reminders_enabled": 1,
            }]
        elif "from item_reminder_settings" in sql:
            self.result = [{
                "item_record_id": 11,
                "reminder_time": None,
                "email_enabled": 0,
                "slack_enabled": 1,
            }]
        elif "from item_reminder_rules as selected" in sql:
            self.result = [{
                "item_record_id": 11,
                "reminder_rule_id": 8,
            }]
        elif "from item_reminder_recipients as selected" in sql:
            self.result = [{
                "email_recipient_id": 8,
                "company_id": 3,
                "item_record_id": 11,
                "email_recipient_status": "active",
                "email_recipient_enabled": 0,
                "email_recipient_employee_id": None,
            }]
        elif "from item_reminder_recipients" in sql:
            self.result = [{
                "item_record_id": 11,
                "recipient_id": 8,
            }]
        elif "select channel, enabled from notification_templates" in sql:
            self.result = [
                {"channel": "slack", "enabled": 1},
                {"channel": "email", "enabled": 1},
                {"channel": "sms", "enabled": 1},
            ]
        else:
            self.result = None

    def fetchone(self):
        return self.result

    def fetchall(self):
        return self.result

    def close(self):
        pass


class UpcomingConnection:
    def __init__(self, cursor):
        self.fake_cursor = cursor

    def cursor(self, dictionary=False):
        if not dictionary:
            raise AssertionError("Scheduler should use dictionary rows.")
        return self.fake_cursor

    def close(self):
        pass


class QuerySequenceCursor:
    def __init__(self, results, *, selected_rule_ids=range(1, 9)):
        self.results = iter(results)
        self.selected_rule_ids = tuple(selected_rule_ids)
        item_rows = next(
            (
                result
                for result in results
                if isinstance(result, list)
                and result
                and isinstance(result[0], dict)
                and "item_record_id" in result[0]
            ),
            [],
        )
        item_ids = {item["item_record_id"] for item in item_rows}
        self.item_ids = item_ids
        self.result = None
        self.queries = []

    def execute(self, query, params=()):
        sql = " ".join(query.lower().split())
        self.queries.append(sql)
        if "from reminder_rules" in sql:
            self.result = canonical_reminder_rules()
        elif "from item_reminder_settings" in sql:
            self.result = [
                {
                    "item_record_id": item_id,
                    "reminder_time": None,
                    "email_enabled": 1,
                    "slack_enabled": 1,
                }
                for item_id in self.item_ids
            ]
        elif "from item_reminder_rules as selected" in sql:
            self.result = [
                {
                    "item_record_id": item_id,
                    "reminder_rule_id": rule_id,
                }
                for item_id in self.item_ids
                for rule_id in self.selected_rule_ids
            ]
        elif "from item_reminder_recipients as selected" in sql:
            self.result = []
        elif "from item_reminder_recipients" in sql:
            self.result = []
        elif "from recipient_email_addresses as rea" in sql:
            self.result = []
        else:
            self.result = next(self.results)

    def fetchone(self):
        return self.result

    def fetchall(self):
        return self.result


class EmailAssociationGuardCursor(QuerySequenceCursor):
    def execute(self, query, params=()):
        sql = " ".join(query.lower().split())
        if "from recipient_email_addresses as rea" in sql:
            raise RuntimeError("Email association query must not run for Slack.")
        super().execute(query, params)


def canonical_reminder_rules():
    definitions = (
        ("6_MONTHS", "6 Months Before", "months", 6),
        ("5_MONTHS", "5 Months Before", "months", 5),
        ("4_MONTHS", "4 Months Before", "months", 4),
        ("3_MONTHS", "3 Months Before", "months", 3),
        ("2_MONTHS", "2 Months Before", "months", 2),
        ("1_MONTH", "1 Month Before", "months", 1),
        ("DAILY", "Daily Reminder", "days", 1),
        ("EXPIRY_DAY", "On Expiry Date", "days", 0),
    )
    return [
        {
            "id": index,
            "rule_code": code,
            "name": name,
            "interval_unit": unit,
            "interval_value": value,
        }
        for index, (code, name, unit, value) in enumerate(definitions, start=1)
    ]


def due_reminders(
    *,
    recipient_status="active",
    slack_recipient_status="active",
    slack_recipient_enabled=1,
    slack_channel="C123",
    template_enabled=True,
    employee_id=2,
    recipient_id=8,
    slack_recipient_id=8,
    slack_user_id=None,
    expiry_date=datetime(2026, 12, 1, 9, 0, 1),
    default_channel="CDEFAULT",
    created_at=None,
    expiry_schedule_changed_timestamp=None,
):
    if created_at is None:
        created_at = datetime(
            2026,
            11,
            1,
            tzinfo=ZoneInfo("America/New_York"),
        )
    item = {
        "item_record_id": 11,
        "item_id": "CERT-11",
        "item_name": "Certificate",
        "company_id": 3,
        "company_name": "NextGen Solutions Corporation",
        "employee_id": employee_id,
        "expiry_date": expiry_date,
        "created_at_timestamp": created_at.timestamp(),
        "expiry_schedule_changed_timestamp": (
            expiry_schedule_changed_timestamp
        ),
        "employee_name": "Example Employee",
        "recipient_id": recipient_id,
        "recipient_status": recipient_status,
        "recipient_email_enabled": 1,
        "sms_enabled": 1,
        "slack_recipient_id": slack_recipient_id,
        "slack_recipient_status": slack_recipient_status,
        "slack_recipient_enabled": slack_recipient_enabled,
        "slack_employee_id": employee_id,
        "slack_employee_name": "Example Employee" if employee_id else None,
        "slack_user_id": slack_user_id,
        "slack_channel": slack_channel,
        "renewal_cycle_id": "cycle-1",
    }
    rule = {
        "id": 3,
        "rule_code": "EXPIRY_DAY",
        "name": "On Expiry Date",
        "interval_unit": "days",
        "interval_value": 0,
    }
    templates = {
        "email": {"enabled": True, "body": "Email must not be sent."},
        "sms": {"enabled": True, "body": "SMS must not be sent."},
        "slack": {
            "enabled": template_enabled,
            "body": "{company_name}: {item_name} expires {expiry_date}",
        },
    }
    return [item], [rule], templates, [(item, rule)]


def retry_reminder(
    *,
    existing,
    attempted_at,
    recipient_status="active",
    slack_enabled=1,
    template_enabled=True,
    slack_channel="C123",
    slack_user_id=None,
):
    return {
        "reminder_log_id": existing["id"],
        "item_record_id": 11,
        "employee_id": 2,
        "recipient_id": 8,
        "reminder_rule_id": 3,
        "renewal_cycle_id": "cycle-1",
        "timezone_snapshot": "America/New_York",
        "retry_count": existing["retry_count"],
        "attempted_at": attempted_at,
        "next_retry_at": existing.get(
            "next_retry_at",
            attempted_at + timedelta(minutes=5),
        ),
        "scheduled_date": date(2026, 12, 1),
        "scheduled_time": time(0, 0),
        "message_snapshot": "NextGen Solutions Corporation: Certificate expires 2026-12-01",
        "error_message": "Slack API request timed out.",
        "current_cycle_id": "cycle-1",
        "item_id": "CERT-11",
        "item_name": "Certificate",
        "company_id": 3,
        "company_name": "NextGen Solutions Corporation",
        "expiry_date": datetime(2027, 1, 1, 9, 0),
        "employee_name": None,
        "rule_name": "On Expiry Date",
        "recipient_status": recipient_status,
        "slack_enabled": slack_enabled,
        "slack_channel": slack_channel,
        "slack_user_id": slack_user_id,
    }


class SlackSchedulerDeliveryTests(unittest.TestCase):
    def setUp(self):
        configuration_patch = patch.object(
            scheduler_model,
            "_get_item_configuration_delivery_error",
            return_value=None,
        )
        configuration_patch.start()
        self.addCleanup(configuration_patch.stop)

    def test_terminal_daily_skip_is_separate_from_successful_history(self):
        items, _rules, _templates, _due = due_reminders(
            expiry_date=datetime(2026, 12, 4, 9, 0, 1),
        )
        item = items[0]
        daily_rule = {
            "id": 3,
            "rule_code": "DAILY",
            "name": "Daily",
            "interval_unit": "days",
            "interval_value": 1,
        }
        due_items = []
        for day in (1, 2):
            daily_item = dict(item)
            daily_item["_scheduled_at"] = datetime(2026, 12, day, 9, 0)
            due_items.append((daily_item, daily_rule))
        existing = {
            "id": 42,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "scheduled_date": date(2026, 12, 1),
            "rule_code": "DAILY",
            "channel": "slack",
            "status": "skipped",
            "error_message": scheduler_model.PRE_STARTUP_REMINDER_SKIP_REASON,
            "retry_count": 0,
            "attempt_records": [],
        }

        with patch.object(
            scheduler_model,
            "_record_slack_processing_status",
            wraps=scheduler_model._record_slack_processing_status,
        ) as record_status:
            result, _cursor, send = self.run_scheduler(
                existing=existing,
                run_type="automatic",
                now=datetime(
                    2026, 12, 2, 9, 0,
                    tzinfo=ZoneInfo("America/New_York"),
                ),
                startup_at=datetime(
                    2026, 12, 2, 8, 0,
                    tzinfo=ZoneInfo("America/New_York"),
                ),
                expiry_date=datetime(2026, 12, 4, 9, 0, 1),
                due_items=due_items,
            )

        record_status.assert_called()
        self.assertEqual(result["successfulNotifications"], 1)
        send.assert_called_once()

    def test_status_and_retry_queries_scope_cycles_and_latest_attempts(self):
        _items, _rules, _templates, due = due_reminders()
        cursor = FakeCursor()

        scheduler_model._get_existing_slack_reminder_statuses(cursor, due)
        status_query = cursor.queries[-1]
        self.assertIn(
            "rl.scheduled_date",
            status_query,
        )
        self.assertIn(
            "rl.sent_at",
            status_query,
        )

        scheduler_model._get_slack_retry_candidates(cursor)
        retry_query = " ".join(cursor.queries[-1].lower().split())
        self.assertIn(
            "select attempts.reminder_log_id, max(attempts.attempt_number) "
            "as attempt_number",
            retry_query,
        )
        self.assertIn(
            "where candidate_log.channel = 'slack' "
            "and candidate_log.status = 'retrying'",
            retry_query,
        )
        self.assertIn("group by attempts.reminder_log_id", retry_query)
        self.assertIn(
            "latest.attempt_number = latest_attempt.attempt_number",
            retry_query,
        )
        self.assertNotIn(
            "latest.attempt_number = ( select max(",
            retry_query,
        )

        scheduler_model._recover_stale_pending_reminders(
            cursor,
            datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc),
        )
        recovery_query = " ".join(cursor.queries[-1].lower().split())
        self.assertIn(
            "where candidate_log.channel = 'slack' "
            "and candidate_log.status = 'pending'",
            recovery_query,
        )
        self.assertIn(
            "candidate_run.run_type = 'automatic' "
            "and candidate_run.status = 'running'",
            recovery_query,
        )
        self.assertIn("group by attempts.reminder_log_id", recovery_query)
        self.assertIn(
            "latest.attempt_number = latest_attempt.attempt_number",
            recovery_query,
        )
        self.assertNotIn(
            "latest.attempt_number = ( select max(",
            recovery_query,
        )

    def test_startup_eligibility_compares_instants_across_dst(self):
        startup_at = datetime(2026, 3, 8, 7, 0, tzinfo=timezone.utc)

        self.assertTrue(scheduler_model._is_scheduled_before_startup(
            datetime(2026, 3, 8, 1, 59),
            startup_at,
            "America/New_York",
        ))
        self.assertFalse(scheduler_model._is_scheduled_before_startup(
            datetime(2026, 3, 8, 3, 0),
            startup_at,
            "America/New_York",
        ))
        self.assertFalse(scheduler_model._is_scheduled_before_startup(
            startup_at,
            startup_at,
            "America/New_York",
        ))

    def test_prestartup_due_slack_occurrence_is_permanently_skipped(self):
        zone = ZoneInfo("America/New_York")
        result, cursor, send = self.run_scheduler(
            run_type="automatic",
            now=datetime(2026, 12, 1, 9, 0, tzinfo=zone),
            startup_at=datetime(2026, 12, 1, 9, 0, 1, tzinfo=zone),
            expiry_date=datetime(2026, 12, 1, 9, 0, 1),
            scheduled_at=datetime(2026, 12, 1, 9, 0),
        )

        self.assertEqual(cursor.records_created[0]["status"], "skipped")
        self.assertEqual(
            cursor.records_created[0]["error_message"],
            scheduler_model.PRE_STARTUP_REMINDER_SKIP_REASON,
        )
        self.assertEqual(result["successfulNotifications"], 0)
        send.assert_not_called()

    def test_prestartup_slack_retry_is_not_reactivated(self):
        existing = {
            "id": 42,
            "status": "retrying",
            "renewal_cycle_id": "cycle-1",
            "retry_count": 1,
        }
        candidate = retry_reminder(
            existing=existing,
            attempted_at=datetime(2026, 12, 1, 8, 50),
        )
        result, cursor, send = self.run_scheduler(
            existing=existing,
            retry_candidates=[candidate],
            run_type="automatic",
            now=datetime(
                2026, 12, 1, 9, 0,
                tzinfo=ZoneInfo("America/New_York"),
            ),
            startup_at=datetime(
                2026, 12, 1, 9, 0, 1,
                tzinfo=ZoneInfo("America/New_York"),
            ),
        )

        self.assertEqual(existing["status"], "skipped")
        self.assertEqual(
            existing["error_message"],
            scheduler_model.PRE_STARTUP_REMINDER_SKIP_REASON,
        )
        self.assertEqual(result["successfulNotifications"], 0)
        send.assert_not_called()

    def test_slack_scheduler_logs_substage_durations(self):
        with self.assertLogs("models.scheduler_model", level="INFO") as logs:
            self.run_scheduler()

        output = "\n".join(logs.output)
        for stage in (
            "Slack due loading duration_ms=",
            "Slack reminder filtering duration_ms=",
            "Slack reservation/claim duration_ms=",
            "Slack API delivery duration_ms=",
            "Activity Log persistence duration_ms=",
        ):
            self.assertIn(stage, output)

    def run_scheduler(
        self,
        *,
        stop_all=False,
        existing=None,
        attempts=0,
        item_status="active",
        slack_recipient_status="active",
        slack_recipient_enabled=1,
        slack_channel="C123",
        template_enabled=True,
        retry_candidates=None,
        run_type="manual",
        slack_enabled=True,
        completed_today=0,
        include_new_due=True,
        now=None,
        send_result=None,
        stale_pending=None,
        employee_id=2,
        recipient_id=8,
        slack_recipient_id=8,
        slack_user_id=None,
        expiry_date=datetime(2026, 12, 1, 9, 0, 1),
        default_channel="CDEFAULT",
        created_at=None,
        expiry_schedule_changed_timestamp=None,
        scheduled_at=None,
        latest_item_state=None,
        due_items=None,
        item_offset=0,
        item_batch_size=None,
        startup_at=None,
    ):
        due_data = due_reminders(
            recipient_status=item_status,
            slack_recipient_status=slack_recipient_status,
            slack_recipient_enabled=slack_recipient_enabled,
            slack_channel=slack_channel,
            template_enabled=template_enabled,
            employee_id=employee_id,
            recipient_id=recipient_id,
            slack_recipient_id=slack_recipient_id,
            slack_user_id=slack_user_id,
            expiry_date=expiry_date,
            created_at=created_at,
            expiry_schedule_changed_timestamp=(
                expiry_schedule_changed_timestamp
            ),
        )
        if due_items is not None:
            due_data = (*due_data[:3], due_items)
        if scheduled_at is not None:
            item = due_data[0][0]
            item["_scheduled_at"] = scheduled_at
            rule = due_data[1][0]
            rule.update({
                "rule_code": "DAILY",
                "interval_value": 1,
            })
            due_data = (*due_data[:3], [(item, rule)])
        fake_cursor = FakeCursor(
            stop_all=stop_all,
            existing=existing,
            attempts=attempts,
            retry_candidates=retry_candidates,
            completed_today=completed_today,
            stale_pending=stale_pending,
        )
        item = due_data[0][0]
        item_state = {
            "expiry_date": item["expiry_date"],
            "created_at_timestamp": item["created_at_timestamp"],
            "expiry_schedule_changed_timestamp": item.get(
                "expiry_schedule_changed_timestamp"
            ),
        }
        if latest_item_state is not None:
            item_state.update(latest_item_state)
        fake_cursor.latest_item_states[item["item_record_id"]] = item_state
        for candidate in retry_candidates or []:
            fake_cursor.latest_item_states[candidate["item_record_id"]] = {
                "expiry_date": candidate.get("expiry_date"),
                "created_at_timestamp": candidate.get(
                    "created_at_timestamp"
                ),
                "expiry_schedule_changed_timestamp": candidate.get(
                    "expiry_schedule_changed_timestamp"
                ),
            }
        if latest_item_state is not None:
            for candidate in retry_candidates or []:
                fake_cursor.latest_item_states[
                    candidate["item_record_id"]
                ].update(latest_item_state)
        fake_connection = FakeConnection(fake_cursor)
        with patch.dict(os.environ, {
            "SLACK_ENABLED": str(slack_enabled).lower(),
            "SLACK_BOT_TOKEN": "xoxb-fake-test-token",
            "SLACK_DEFAULT_CHANNEL": default_channel,
            "SLACK_COMPANY_NAME": "Test Company",
        }):
            with patch.object(
                scheduler_model,
                "_get_connection",
                return_value=fake_connection,
            ):
                with patch.object(
                    scheduler_model,
                    "_get_due_reminders",
                    return_value=due_data,
                ) as due_query:
                    with patch.object(
                        scheduler_model,
                        "send_slack_message",
                        return_value=send_result or {
                            "success": True,
                            "error": None,
                            "provider_message_id": "1712345678.000001",
                            "channel": "C123",
                        },
                    ) as send:
                        result = scheduler_model.run_slack_scheduler(
                            7,
                            now=now or datetime(
                                2026, 12, 1, 9, 0, 1,
                                tzinfo=ZoneInfo("America/New_York"),
                            ),
                            run_type=run_type,
                            include_new_due=include_new_due,
                            item_offset=item_offset,
                            item_batch_size=item_batch_size,
                            startup_at=startup_at,
                        )
                        if due_query.called:
                            self.assertEqual(
                                due_query.call_args.kwargs["execution_time"],
                                time(9, 0),
                            )
                            self.assertFalse(
                                due_query.call_args.kwargs.get(
                                    "include_email_recipients",
                                    True,
                                )
                            )
        return result, fake_cursor, send

    def test_empty_automatic_batch_returns_complete_worker_result(self):
        result, _cursor, send = self.run_scheduler(
            run_type="automatic",
            due_items=[],
            item_batch_size=100,
        )

        self.assertEqual(result["successfulNotifications"], 0)
        self.assertEqual(result["failedNotifications"], 0)
        self.assertEqual(result["recoveredNotifications"], 0)
        self.assertEqual(result["recoveryCandidates"], 0)
        self.assertEqual(result["retryScheduled"], 0)
        self.assertEqual(result["skippedReminders"], [])
        self.assertFalse(result["batchHasMoreItems"])
        send.assert_not_called()

    def test_success_records_provider_message_id(self):
        result, cursor, send = self.run_scheduler()
        self.assertEqual(result["eligibleReminders"], 1)
        self.assertEqual(result["successfulNotifications"], 1)
        self.assertEqual(result["failedNotifications"], 0)
        send.assert_called_once()
        self.assertEqual(cursor.records_created[0]["status"], "sent")
        self.assertEqual(
            cursor.records_created[0]["scheduled_date"],
            date(2026, 12, 1),
        )
        self.assertEqual(
            cursor.records_created[0]["scheduled_time"],
            time(9, 0, 1),
        )
        self.assertEqual(
            cursor.attempt_records[0]["provider_message_id"],
            "1712345678.000001",
        )
        self.assertEqual(
            cursor.records_created[0]["message_snapshot"],
            "NextGen Solutions Corporation: Certificate expires 12/01/2026 09:00:01",
        )
        self.assertEqual(len(cursor.activity_records), 2)
        attempt_details = json.loads(cursor.activity_records[0][-1])
        self.assertEqual(attempt_details["attempt_number"], 1)
        self.assertEqual(attempt_details["delivery_result"], "sent")
        self.assertEqual(
            attempt_details["provider_message_id"],
            "1712345678.000001",
        )

    def test_precreation_reminder_is_not_persisted_for_slack(self):
        zone = ZoneInfo("America/New_York")
        created_at = datetime(2026, 12, 21, 17, 2, tzinfo=zone)
        result, cursor, send = self.run_scheduler(
            run_type="automatic",
            now=datetime(2026, 12, 21, 17, 3, tzinfo=zone),
            expiry_date=datetime(2026, 12, 21, 17, 1),
            created_at=created_at,
        )

        self.assertEqual(cursor.records_created, [])
        self.assertIsNone(result)
        send.assert_not_called()

    def test_reminder_before_expiry_schedule_change_is_not_persisted_for_slack(self):
        zone = ZoneInfo("America/New_York")
        result, cursor, send = self.run_scheduler(
            run_type="automatic",
            now=datetime(2026, 12, 22, 11, 0, tzinfo=zone),
            expiry_date=datetime(2026, 12, 31, 9, 0, 1),
            expiry_schedule_changed_timestamp=datetime(
                2026, 12, 22, 10, 30, tzinfo=zone
            ).timestamp(),
            scheduled_at=datetime(2026, 12, 22, 9, 0),
        )

        self.assertEqual(cursor.records_created, [])
        self.assertIsNone(result)
        send.assert_not_called()

    def test_schedule_change_after_due_lookup_blocks_slack_before_provider(self):
        zone = ZoneInfo("America/New_York")
        result, cursor, send = self.run_scheduler(
            run_type="automatic",
            now=datetime(2026, 12, 22, 11, 0, tzinfo=zone),
            expiry_date=datetime(2026, 12, 31, 9, 0, 1),
            expiry_schedule_changed_timestamp=datetime(
                2026, 12, 21, 10, 0, tzinfo=zone
            ).timestamp(),
            scheduled_at=datetime(2026, 12, 22, 9, 0),
            latest_item_state={
                "expiry_schedule_changed_timestamp": datetime(
                    2026, 12, 22, 10, 30, tzinfo=zone
                ).timestamp(),
            },
        )

        self.assertEqual(cursor.records_created[0]["status"], "skipped")
        self.assertEqual(result["successfulNotifications"], 0)
        self.assertTrue(any(
            "from items as i" in query
            and "expiry_schedule_changed_timestamp" in query
            for query in cursor.queries
        ))
        send.assert_not_called()

    def test_slack_delivers_next_daily_reminder_after_schedule_change(self):
        zone = ZoneInfo("America/New_York")
        result, cursor, send = self.run_scheduler(
            run_type="automatic",
            now=datetime(2026, 12, 23, 10, 0, tzinfo=zone),
            expiry_date=datetime(2026, 12, 31, 9, 0, 1),
            expiry_schedule_changed_timestamp=datetime(
                2026, 12, 22, 10, 30, tzinfo=zone
            ).timestamp(),
            scheduled_at=datetime(2026, 12, 23, 9, 0),
        )

        self.assertEqual(result["successfulNotifications"], 1)
        self.assertEqual(cursor.records_created[0]["status"], "sent")
        send.assert_called_once()

    def test_expiry_time_changed_after_occurrence_does_not_persist_slack_reminder(self):
        zone = ZoneInfo("America/New_York")
        result, cursor, send = self.run_scheduler(
            run_type="automatic",
            now=datetime(2026, 12, 22, 11, 19, tzinfo=zone),
            expiry_date=datetime(2026, 12, 31, 10, 30),
            expiry_schedule_changed_timestamp=datetime(
                2026, 12, 22, 11, 0, tzinfo=zone
            ).timestamp(),
            scheduled_at=datetime(2026, 12, 22, 10, 30),
        )

        self.assertEqual(cursor.records_created, [])
        self.assertIsNone(result)
        send.assert_not_called()

    def test_precreation_slack_retry_is_terminal(self):
        zone = ZoneInfo("America/New_York")
        existing = {
            "id": 42,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "channel": "slack",
            "status": "retrying",
            "retry_count": 1,
        }
        candidate = retry_reminder(
            existing=existing,
            attempted_at=datetime(2026, 12, 1, 8, 50),
        )
        candidate["created_at_timestamp"] = datetime(
            2026, 12, 1, 9, 30, tzinfo=zone
        ).timestamp()
        candidate["expiry_date"] = datetime(2026, 12, 2, 9, 0)

        result, _cursor, send = self.run_scheduler(
            existing=existing,
            retry_candidates=[candidate],
            run_type="automatic",
            include_new_due=False,
            now=datetime(2026, 12, 1, 9, 0, tzinfo=zone),
        )

        self.assertEqual(existing["status"], "skipped")
        self.assertIn("before the item was created", existing["error_message"])
        self.assertEqual(result["successfulNotifications"], 0)
        send.assert_not_called()

    def test_slack_retry_before_expiry_schedule_change_is_terminal(self):
        zone = ZoneInfo("America/New_York")
        existing = {
            "id": 42,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "channel": "slack",
            "status": "retrying",
            "retry_count": 1,
        }
        candidate = retry_reminder(
            existing=existing,
            attempted_at=datetime(2026, 12, 1, 8, 50),
        )
        candidate["expiry_schedule_changed_timestamp"] = datetime(
            2026, 12, 1, 0, 1, tzinfo=zone
        ).timestamp()

        result, _cursor, send = self.run_scheduler(
            existing=existing,
            retry_candidates=[candidate],
            run_type="automatic",
            include_new_due=False,
            now=datetime(2026, 12, 1, 9, 0, tzinfo=zone),
        )

        self.assertEqual(existing["status"], "skipped")
        self.assertIn(
            "expiry schedule was last changed",
            existing["error_message"],
        )
        self.assertEqual(result["successfulNotifications"], 0)
        send.assert_not_called()

    def test_schedule_change_after_slack_retry_lookup_blocks_provider(self):
        zone = ZoneInfo("America/New_York")
        existing = {
            "id": 42,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "channel": "slack",
            "status": "retrying",
            "retry_count": 1,
        }
        candidate = retry_reminder(
            existing=existing,
            attempted_at=datetime(2026, 12, 1, 8, 50),
        )
        candidate.update({
            "created_at_timestamp": datetime(
                2025, 1, 1, tzinfo=zone
            ).timestamp(),
            "expiry_schedule_changed_timestamp": datetime(
                2026, 11, 30, 10, 0, tzinfo=zone
            ).timestamp(),
        })

        result, _cursor, send = self.run_scheduler(
            existing=existing,
            retry_candidates=[candidate],
            run_type="automatic",
            include_new_due=False,
            now=datetime(2026, 12, 1, 9, 0, tzinfo=zone),
            latest_item_state={
                "expiry_schedule_changed_timestamp": datetime(
                    2026, 12, 1, 0, 1, tzinfo=zone
                ).timestamp(),
            },
        )

        self.assertEqual(existing["status"], "skipped")
        self.assertEqual(result["successfulNotifications"], 0)
        send.assert_not_called()

    def test_expiry_between_reservation_and_provider_prevents_slack_delivery(self):
        zone = ZoneInfo("America/New_York")
        expiry = datetime(2026, 12, 1, 9, 0, 5)
        now = expiry
        calls = [0]

        def clock(_now, _timezone_name):
            calls[0] += 1
            value = (
                now.astimezone(timezone.utc)
                if calls[0] <= 3
                else (expiry.replace(tzinfo=zone).astimezone(timezone.utc)
                      + timedelta(seconds=40))
            )
            return value

        with patch.object(scheduler_model, "_scheduler_now_utc", side_effect=clock):
            result, cursor, send = self.run_scheduler(
                expiry_date=expiry,
                now=now,
            )

        self.assertEqual(result["successfulNotifications"], 0)
        self.assertEqual(result["failedNotifications"], 1)
        self.assertEqual(cursor.records_created[0]["status"], "failed")
        self.assertIn("expired before provider delivery",
                      cursor.records_created[0]["error_message"])
        send.assert_not_called()

    def test_rule_schedule_preserves_datetime_and_clamps_month_end(self):
        scheduled = scheduler_model._scheduled_datetime(
            datetime(2026, 3, 31, 10, 22, 35),
            "months",
            1,
        )
        daily = scheduler_model._scheduled_datetime(
            datetime(2026, 12, 3, 10, 22, 35),
            "days",
            1,
        )

        self.assertEqual(scheduled, datetime(2026, 2, 28, 10, 22, 35))
        self.assertEqual(daily, datetime(2026, 12, 2, 10, 22, 35))

    def test_expiry_comparison_uses_the_complete_instant(self):
        zone = ZoneInfo("America/New_York")
        now = datetime(2026, 12, 21, 14, 23, tzinfo=zone)
        cases = (
            (datetime(2026, 12, 21, 12, 5, 3), True),
            (datetime(2026, 12, 21, 12, 6, 3), True),
            (datetime(2026, 12, 21, 14, 23), True),
            (datetime(2026, 12, 22, 0, 0), False),
            (datetime(2026, 12, 25, 13, 15, 1), False),
            (datetime(2026, 12, 20, 23, 59, 59), True),
        )
        for expiry, expected in cases:
            with self.subTest(expiry=expiry):
                self.assertEqual(
                    scheduler_model._is_item_expired(
                        {"expiry_date": expiry},
                        now,
                        "America/New_York",
                    ),
                    expected,
                )

        equivalent_utc_expiry = datetime(
            2026,
            12,
            21,
            19,
            23,
            tzinfo=timezone.utc,
        )
        self.assertTrue(scheduler_model._is_item_expired(
            {"expiry_date": equivalent_utc_expiry},
            now,
            "America/New_York",
        ))

    def test_expiry_comparison_is_consistent_across_dst_transition(self):
        zone = ZoneInfo("America/New_York")
        before_transition = datetime(2026, 3, 8, 1, 59, 59, tzinfo=zone)
        at_transition = datetime(2026, 3, 8, 3, 0, tzinfo=zone)
        item = {"expiry_date": at_transition}

        self.assertFalse(scheduler_model._is_item_expired(
            item,
            before_transition,
            "America/New_York",
        ))
        self.assertTrue(scheduler_model._is_item_expired(
            item,
            at_transition,
            "America/New_York",
        ))

        first_one_thirty = datetime(
            2026,
            11,
            1,
            1,
            30,
            tzinfo=zone,
            fold=0,
        )
        second_one_thirty = datetime(
            2026,
            11,
            1,
            1,
            30,
            tzinfo=zone,
            fold=1,
        )
        self.assertFalse(scheduler_model._is_item_expired(
            {"expiry_date": second_one_thirty},
            first_one_thirty,
            "America/New_York",
        ))
        self.assertTrue(scheduler_model._is_item_expired(
            {"expiry_date": second_one_thirty},
            second_one_thirty,
            "America/New_York",
        ))

    def test_due_generation_skips_expired_but_keeps_future_expiry(self):
        rule = {
            "id": 3,
            "rule_code": "1_MONTH",
            "name": "1 Month Before",
            "interval_unit": "months",
            "interval_value": 1,
        }
        now = datetime(2026, 12, 21, 14, 23)
        expired = {
            "item_record_id": 11,
            "expiry_date": datetime(2026, 12, 21, 12, 5, 3),
        }
        future = {
            "item_record_id": 12,
            "expiry_date": datetime(2027, 1, 21, 19, 22, tzinfo=timezone.utc),
        }

        due = scheduler_model._expand_due_reminders(
            [expired, future],
            [rule],
            now,
            "America/New_York",
        )

        self.assertEqual(due, [(future, rule)])

    def test_recovery_partition_skips_expired_and_preserves_live_occurrence(self):
        now = datetime(
            2026,
            12,
            21,
            14,
            23,
            tzinfo=ZoneInfo("America/New_York"),
        )
        rule = {
            "id": 3,
            "rule_code": "1_DAY",
            "name": "1 Day Before",
            "interval_unit": "days",
            "interval_value": 1,
        }
        expired = {
            "item_record_id": 11,
            "renewal_cycle_id": "expired",
            "expiry_date": datetime(2026, 12, 21, 12, 5, 3),
            "_scheduled_at": datetime(2026, 12, 21, 9, 0),
        }
        live = {
            "item_record_id": 12,
            "renewal_cycle_id": "live",
            "expiry_date": datetime(2026, 12, 25, 13, 15, 1),
            "_scheduled_at": datetime(2026, 12, 21, 9, 0),
        }
        due = [(expired, rule), (live, rule)]
        slack_current, slack_missed = (
            scheduler_model._partition_automatic_due_reminders(
                due,
                now,
                {},
                "America/New_York",
                timedelta(days=2),
            )
        )
        email_current, email_missed = (
            scheduler_model._partition_automatic_email_due_reminders(
                due,
                now,
                {},
                "America/New_York",
                timedelta(days=2),
            )
        )

        self.assertEqual(slack_current, [due[1]])
        self.assertEqual(slack_missed, [])
        self.assertEqual(email_current, [due[1]])
        self.assertEqual(email_missed, [])

    def test_terminal_catch_up_skip_is_not_reactivated(self):
        item = {
            "item_record_id": 11,
            "renewal_cycle_id": "cycle-1",
            "expiry_date": datetime(2026, 12, 25, 9, 0),
            "_scheduled_at": datetime(2026, 12, 21, 9, 0),
        }
        rule = {
            "id": 3,
            "rule_code": "DAILY",
            "name": "Daily Reminder",
            "interval_unit": "days",
            "interval_value": 1,
        }
        key = scheduler_model._reminder_status_key(item, rule)
        existing = {
            key: {
                "status": "skipped",
                "attempt_count": 0,
                "error_message": (
                    "Skipped because its scheduled time was more than "
                    "1440 minutes overdue, beyond the configured Slack "
                    "catch-up window."
                ),
            }
        }

        current, missed = scheduler_model._partition_automatic_due_reminders(
            [(item, rule)],
            datetime(2026, 12, 21, 14, 23),
            existing,
            "America/New_York",
            timedelta(days=2),
        )

        self.assertEqual(current, [])
        self.assertEqual(missed, [])

    def test_terminal_skipped_slack_occurrence_cannot_be_reserved_again(self):
        reason = (
            "Skipped because its scheduled time was more than 1440 minutes "
            "overdue, beyond the configured Slack catch-up window."
        )
        existing = {
            "id": 42,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "channel": "slack",
            "status": "skipped",
            "scheduled_date": date(2026, 11, 25),
            "error_message": reason,
        }
        cursor = FakeCursor(existing=existing)
        item = {
            "item_record_id": 11,
            "renewal_cycle_id": "cycle-1",
            "expiry_date": datetime(2026, 12, 25, 9, 0),
        }
        rule = {
            "id": 3,
            "rule_code": "1_MONTH",
            "interval_unit": "months",
            "interval_value": 1,
        }

        reservation, skip_reason = scheduler_model._reserve_slack_reminder(
            cursor,
            run_id=77,
            item=item,
            rule=rule,
            scheduled_at=datetime(2026, 11, 25, 9, 0),
            timezone_name="America/New_York",
            cycle_id="cycle-1",
            message="reminder",
            reserved_at=datetime(2026, 12, 1, 9, 0),
        )

        self.assertIsNone(reservation)
        self.assertIsNotNone(skip_reason)
        self.assertEqual(existing["status"], "skipped")
        self.assertEqual(cursor.attempt_records, [])

    def test_persisted_historical_skip_does_not_repeat_status_lookup(self):
        created_at = datetime(
            2026,
            12,
            1,
            10,
            0,
            tzinfo=ZoneInfo("America/New_York"),
        )
        existing = {
            "id": 42,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "scheduled_date": date(2026, 12, 1),
            "rule_code": "DAILY",
            "channel": "slack",
            "status": "skipped",
            "error_message": (
                "Skipped because the reminder was scheduled before the item "
                "was created."
            ),
        }

        result, cursor, send = self.run_scheduler(
            existing=existing,
            run_type="automatic",
            now=datetime(
                2026,
                12,
                1,
                10,
                0,
                tzinfo=ZoneInfo("America/New_York"),
            ),
            expiry_date=datetime(2026, 12, 6, 15, 15),
            created_at=created_at,
            scheduled_at=datetime(2026, 12, 1, 9, 0),
        )

        self.assertIsNone(result)
        self.assertFalse(any(
            "select rl.id, rl.status" in query
            and "from reminder_log as rl" in query
            for query in cursor.queries
        ))
        send.assert_not_called()

    def test_expired_slack_retry_is_terminal_without_delivery(self):
        existing = {
            "id": 42,
            "status": "retrying",
            "renewal_cycle_id": "cycle-1",
            "retry_count": 1,
        }
        candidate = retry_reminder(
            existing=existing,
            attempted_at=datetime(2026, 12, 21, 12, 0),
        )
        candidate["expiry_date"] = datetime(2026, 12, 21, 12, 5, 3)
        now = datetime(
            2026,
            12,
            21,
            14,
            23,
            tzinfo=ZoneInfo("America/New_York"),
        )

        result, _cursor, send = self.run_scheduler(
            existing=existing,
            retry_candidates=[candidate],
            run_type="automatic",
            include_new_due=False,
            now=now,
        )

        self.assertEqual(existing["status"], "failed")
        self.assertIn("item has expired", result["skippedReminders"][0]["reason"])
        send.assert_not_called()

    def test_automatic_due_catch_up_and_missed_cycle_partition(self):
        items, _, _, due = due_reminders(
            expiry_date=datetime(2026, 12, 3, 13, 0)
        )
        item = items[0]
        rule = {
            **due[0][1],
            "rule_code": "1_DAY",
            "interval_value": 2,
        }
        due = [(item, rule)]
        scheduled = datetime(2026, 12, 1, 13, 0)

        current_due, missed_due = scheduler_model._partition_automatic_due_reminders(
            due,
            scheduled + timedelta(seconds=36),
            {},
        )
        self.assertEqual(current_due, due)
        self.assertEqual(missed_due, [])

        current_due, missed_due = scheduler_model._partition_automatic_due_reminders(
            due,
            scheduled + timedelta(hours=6),
            {},
            "America/New_York",
            timedelta(minutes=1440),
        )
        self.assertEqual(current_due, due)
        self.assertEqual(missed_due, [])

        current_due, missed_due = scheduler_model._partition_automatic_due_reminders(
            due,
            scheduled + timedelta(hours=25),
            {},
            "America/New_York",
            timedelta(minutes=1440),
        )
        self.assertEqual(current_due, [])
        self.assertEqual(missed_due, due)

    def test_friday_to_monday_recovery_keeps_daily_dates_and_avoids_delivered(self):
        rule = {
            "id": 4,
            "rule_code": "DAILY",
            "name": "Daily Reminder",
            "interval_unit": "days",
            "interval_value": 1,
        }
        due = []
        friday = date(2026, 3, 6)
        for offset in range(4):
            item = {
                "item_record_id": 11,
                "renewal_cycle_id": "cycle-1",
                "_scheduled_at": datetime.combine(
                    friday + timedelta(days=offset),
                    time(9, 0),
                ),
            }
            due.append((item, rule))

        monday = datetime(
            2026, 3, 9, 9, 31, tzinfo=ZoneInfo("America/New_York")
        )
        already_sent = scheduler_model._reminder_status_key(*due[0])
        existing = {
            already_sent: {"status": "sent", "attempt_count": 1},
        }
        recovery_window = timedelta(days=5)
        current, missed = scheduler_model._partition_automatic_due_reminders(
            due,
            monday,
            existing,
            "America/New_York",
            recovery_window,
        )

        self.assertEqual(
            [scheduler_model._scheduled_datetime_for(item, rule).date()
             for item, rule in current],
            [date(2026, 3, 7), date(2026, 3, 8), date(2026, 3, 9)],
        )
        self.assertEqual(missed, [])
        self.assertEqual(
            scheduler_model._recovery_reminder_keys(
                current,
                monday,
                "America/New_York",
                timedelta(minutes=1440),
            ),
            {
                scheduler_model._reminder_status_key(*current[0]),
                scheduler_model._reminder_status_key(*current[1]),
            },
        )
        self.assertEqual(
            [item["_scheduled_at"].hour for item, _rule in current],
            [9, 9, 9],
        )

    def test_slack_catch_up_setting_defaults_and_rejects_invalid_values(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SLACK_CATCH_UP_WINDOW_MINUTES", None)
            self.assertEqual(
                scheduler_model._slack_catch_up_window_minutes(),
                32 * 24 * 60,
            )
        with patch.dict(
            os.environ,
            {"SLACK_CATCH_UP_WINDOW_MINUTES": "90"},
        ):
            self.assertEqual(
                scheduler_model._slack_catch_up_window_minutes(),
                90,
            )
        with patch.dict(
            os.environ,
            {"SLACK_CATCH_UP_WINDOW_MINUTES": "invalid"},
        ):
            with self.assertRaisesRegex(
                ValueError,
                "SLACK_CATCH_UP_WINDOW_MINUTES",
            ):
                scheduler_model._slack_catch_up_window_minutes()

    def test_long_backlogs_are_eligible_on_every_resume_weekday(self):
        rule = {
            "id": 4,
            "rule_code": "DAILY",
            "name": "Daily Reminder",
            "interval_unit": "days",
            "interval_value": 1,
        }
        monday = date(2026, 3, 2)

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SLACK_CATCH_UP_WINDOW_MINUTES", None)
            window = timedelta(
                minutes=scheduler_model._slack_catch_up_window_minutes()
            )
            for resume_weekday in range(7):
                resume_date = monday + timedelta(days=resume_weekday)
                for downtime_days in (2, 5, 7, 10, 30):
                    with self.subTest(
                        resume_weekday=resume_weekday,
                        downtime_days=downtime_days,
                    ):
                        item = {
                            "item_record_id": 11,
                            "renewal_cycle_id": "cycle-1",
                            "_scheduled_at": datetime.combine(
                                resume_date - timedelta(days=downtime_days),
                                time(9, 0),
                            ),
                        }
                        current, missed = (
                            scheduler_model._partition_automatic_due_reminders(
                                [(item, rule)],
                                datetime.combine(
                                    resume_date,
                                    time(9, 31),
                                ),
                                {},
                                "America/New_York",
                                window,
                            )
                        )

                        self.assertEqual(current, [(item, rule)])
                        self.assertEqual(missed, [])

    def test_slack_catch_up_processes_09_at_1512(self):
        item = {
            "item_record_id": 11,
            "renewal_cycle_id": "cycle-1",
            "_scheduled_at": datetime(2026, 12, 18, 9, 0),
        }
        rule = {
            "id": 4,
            "rule_code": "DAILY",
            "interval_unit": "days",
            "interval_value": 1,
        }
        current, missed = (
            scheduler_model._partition_automatic_due_reminders(
                [(item, rule)],
                datetime(2026, 12, 18, 15, 12),
                {},
                "America/New_York",
                timedelta(minutes=1440),
            )
        )
        self.assertEqual(current, [(item, rule)])
        self.assertEqual(missed, [])

    def test_automatic_scheduler_does_not_send_after_expiry(self):
        now = datetime(
            2026, 12, 2, 10, 0, tzinfo=ZoneInfo("America/New_York")
        )
        result, cursor, send = self.run_scheduler(
            run_type="automatic",
            now=now,
        )

        self.assertIsNone(result)
        self.assertEqual(cursor.records_created, [])
        self.assertEqual(cursor.attempt_records, [])
        self.assertEqual(cursor.run_records, [])
        send.assert_not_called()

        repeated_result, repeated_cursor, repeated_send = self.run_scheduler(
            run_type="automatic",
            now=now + timedelta(minutes=1),
        )
        self.assertIsNone(repeated_result)
        self.assertEqual(repeated_cursor.records_created, [])
        self.assertEqual(repeated_cursor.run_records, [])
        repeated_send.assert_not_called()

    def test_automatic_scheduler_does_not_reactivate_expired_record(self):
        existing = {
            "id": 42,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "status": "scheduled",
            "renewal_cycle_id": "cycle-1",
        }
        result, cursor, send = self.run_scheduler(
            existing=existing,
            attempts=0,
            run_type="automatic",
            now=datetime(
                2026, 12, 2, 10, 0, tzinfo=ZoneInfo("America/New_York")
            ),
        )

        self.assertIsNone(result)
        self.assertEqual(existing["status"], "scheduled")
        self.assertEqual(cursor.records_created, [])
        self.assertEqual(len(cursor.run_records), 0)
        self.assertEqual(cursor.attempt_records, [])
        send.assert_not_called()

    def test_automatic_scheduler_persists_ineligible_cycle(self):
        result, cursor, send = self.run_scheduler(
            slack_recipient_id=None,
            run_type="automatic",
            expiry_date=datetime(2026, 12, 1, 9, 0, 1),
            now=datetime(
                2026, 12, 1, 9, 0, 1, tzinfo=ZoneInfo("America/New_York")
            ),
        )

        self.assertEqual(result["successfulNotifications"], 0)
        self.assertEqual(cursor.records_created[0]["status"], "skipped")
        self.assertIn("No active recipient", result["skippedReminders"][0]["reason"])
        self.assertEqual(cursor.attempt_records, [])
        self.assertEqual(len(cursor.run_records), 1)
        send.assert_not_called()

        repeated_result, repeated_cursor, repeated_send = self.run_scheduler(
            existing=cursor.records_created[0],
            slack_recipient_id=None,
            run_type="automatic",
            expiry_date=datetime(2026, 12, 1, 9, 0, 1),
            now=datetime(
                2026,
                12,
                2,
                10,
                0,
                tzinfo=ZoneInfo("America/New_York"),
            ),
        )
        self.assertIsNone(repeated_result)
        self.assertEqual(repeated_cursor.records_created, [])
        self.assertEqual(repeated_cursor.run_records, [])
        repeated_send.assert_not_called()

    def test_all_ineligible_activity_is_linked_to_scheduler_run_once(self):
        result, cursor, send = self.run_scheduler(
            slack_recipient_id=None,
            run_type="automatic",
            expiry_date=datetime(2026, 12, 1, 9, 0, 1),
            now=datetime(
                2026,
                12,
                1,
                9,
                0,
                1,
                tzinfo=ZoneInfo("America/New_York"),
            ),
        )

        self.assertEqual(len(cursor.run_records), 1)
        self.assertEqual(len(cursor.activity_records), 1)
        run = cursor.run_records[0]
        activity = cursor.activity_records[0]
        self.assertEqual(activity[5], str(run["id"]))
        self.assertEqual(activity[8], run["id"])
        self.assertEqual(run["status"], "completed")
        self.assertEqual(run["notifications_processed"], 0)
        self.assertEqual(result["successfulNotifications"], 0)
        send.assert_not_called()

    def test_expired_item_does_not_create_missed_activity(self):
        result, cursor, send = self.run_scheduler(
            run_type="automatic",
            expiry_date=datetime(2026, 12, 1, 9, 0, 1),
            now=datetime(
                2026,
                12,
                2,
                10,
                0,
                tzinfo=ZoneInfo("America/New_York"),
            ),
        )

        self.assertIsNone(result)
        self.assertEqual(len(cursor.run_records), 0)
        self.assertEqual(len(cursor.activity_records), 0)
        send.assert_not_called()

    def test_ineligible_cycle_can_be_reevaluated_after_recipient_is_added(self):
        now = datetime(2026, 12, 1, 9, 0, 1, tzinfo=ZoneInfo("America/New_York"))
        first_result, first_cursor, first_send = self.run_scheduler(
            slack_recipient_id=None,
            run_type="automatic",
            expiry_date=datetime(2026, 12, 1, 9, 0, 1),
            now=now,
        )
        first_skipped_record = dict(first_cursor.records_created[0])
        second_result, second_cursor, second_send = self.run_scheduler(
            existing=dict(first_skipped_record),
            run_type="automatic",
            expiry_date=datetime(2026, 12, 1, 9, 0, 1),
            now=now,
        )

        self.assertEqual(first_result["successfulNotifications"], 0)
        self.assertEqual(first_skipped_record["status"], "skipped")
        first_send.assert_not_called()
        self.assertEqual(second_result["successfulNotifications"], 1)
        self.assertEqual(second_cursor.existing["status"], "sent")
        self.assertEqual(second_cursor.records_created, [])
        second_send.assert_called_once()

    def test_disabled_slack_does_not_create_logs_or_attempt_delivery(self):
        result, cursor, send = self.run_scheduler(
            slack_enabled=False,
            run_type="automatic",
            expiry_date=datetime(2026, 12, 1, 9, 0, 1),
            now=datetime(
                2026, 12, 1, 9, 0, 1, tzinfo=ZoneInfo("America/New_York")
            ),
        )

        self.assertIsNone(result)
        self.assertEqual(cursor.records_created, [])
        self.assertEqual(cursor.attempt_records, [])
        send.assert_not_called()

    def test_disabled_slack_does_not_record_overdue_cycle(self):
        result, cursor, send = self.run_scheduler(
            slack_enabled=False,
            run_type="automatic",
            expiry_date=datetime(2026, 12, 1, 9, 0, 1),
            now=datetime(
                2026, 12, 1, 9, 1, tzinfo=ZoneInfo("America/New_York")
            ),
        )

        self.assertIsNone(result)
        self.assertEqual(cursor.records_created, [])
        self.assertEqual(cursor.attempt_records, [])
        send.assert_not_called()

    def test_no_due_reminder_cycle_creates_no_processing_record(self):
        cursor = FakeCursor()
        connection = FakeConnection(cursor)
        with patch.dict(os.environ, {
            "SLACK_ENABLED": "true",
            "SLACK_BOT_TOKEN": "xoxb-fake-test-token",
            "SLACK_DEFAULT_CHANNEL": "CDEFAULT",
        }):
            with patch.object(
                scheduler_model,
                "_get_connection",
                return_value=connection,
            ):
                with patch.object(
                    scheduler_model,
                    "_get_due_reminders",
                    return_value=([], [], {}, []),
                ):
                    with patch.object(
                        scheduler_model,
                        "send_slack_message",
                    ) as send:
                        result = scheduler_model.run_slack_scheduler(
                            None,
                            now=datetime(
                                2026,
                                12,
                                3,
                                14,
                                44,
                                tzinfo=ZoneInfo("America/New_York"),
                            ),
                            run_type="automatic",
                        )

        self.assertIsNone(result)
        self.assertEqual(cursor.records_created, [])
        send.assert_not_called()

    def test_expiry_day_candidate_is_due_at_its_exact_expiry_instant(self):
        rule = {
            "id": 8,
            "rule_code": "EXPIRY_DAY",
            "name": "On Expiry Date",
            "interval_unit": "days",
            "interval_value": 0,
        }
        item = {
            "item_record_id": 11,
            "expiry_date": datetime(2026, 12, 3, 13, 0),
            "created_at_timestamp": datetime(
                2026,
                12,
                1,
                tzinfo=ZoneInfo("America/New_York"),
            ).timestamp(),
        }
        templates = [{"channel": "slack", "enabled": 1, "body": "expiry"}]
        before_due = QuerySequenceCursor(
            [[item], templates],
            selected_rule_ids=[8],
        )
        due_now = QuerySequenceCursor(
            [[item], templates],
            selected_rule_ids=[8],
        )

        due_before_expiry = scheduler_model._get_due_reminders(
            before_due,
            datetime(2026, 12, 3, 12, 59, 59),
            "America/New_York",
            execution_time=time(9, 0),
        )
        self.assertEqual(len(due_before_expiry[3]), 0)
        due = scheduler_model._get_due_reminders(
            due_now,
            datetime(2026, 12, 3, 13, 0),
            "America/New_York",
            execution_time=time(9, 0),
        )[3]
        self.assertEqual(len(due), 1)
        self.assertEqual(
            scheduler_model._scheduled_datetime(
                item["expiry_date"],
                rule["interval_unit"],
                rule["interval_value"],
            ),
            datetime(2026, 12, 3, 13, 0),
        )

    def test_daily_occurrence_uses_expiry_clock_for_due_selection(self):
        item = {
            "item_record_id": 11,
            "expiry_date": datetime(2026, 12, 26, 15, 15),
            "created_at_timestamp": datetime(
                2026,
                12,
                20,
                tzinfo=ZoneInfo("America/New_York"),
            ).timestamp(),
        }
        rule = {
            "id": 4,
            "rule_code": "DAILY",
            "name": "Daily Reminder",
            "interval_unit": "days",
            "interval_value": 1,
        }
        before_due = scheduler_model._expand_due_reminders(
            [item],
            [rule],
            datetime(2026, 12, 23, 15, 14, 59),
            "America/New_York",
            time(9, 0),
        )
        due = scheduler_model._expand_due_reminders(
            [item],
            [rule],
            datetime(2026, 12, 23, 15, 15),
            "America/New_York",
            time(9, 0),
        )

        self.assertNotIn(
            date(2026, 12, 23),
            {candidate["_scheduled_at"].date() for candidate, _ in before_due},
        )
        today_occurrence = next(
            candidate
            for candidate, _ in due
            if candidate["_scheduled_at"].date() == date(2026, 12, 23)
        )
        configured_due = scheduler_model._apply_configured_execution_time(
            [(today_occurrence, rule)],
            "America/New_York",
            time(9, 0),
        )
        self.assertEqual(
            scheduler_model._scheduled_datetime_for(*configured_due[0]),
            datetime(2026, 12, 23, 15, 15),
        )

    def test_daily_rule_expands_item_lookup_horizon_to_one_month(self):
        now = datetime(2026, 12, 22, 12, 0)
        daily_rule = {
            "rule_code": "DAILY",
            "interval_unit": "days",
            "interval_value": 1,
        }

        self.assertEqual(
            scheduler_model._max_expiry_datetime(now, [daily_rule]),
            datetime(2027, 1, 22, 12, 0),
        )

    def test_daily_due_check_preserves_expiry_clock_across_spring_forward(self):
        zone = ZoneInfo("America/New_York")
        item = {
            "item_record_id": 11,
            "expiry_date": datetime(2027, 3, 20, 15, 15),
            "created_at_timestamp": datetime(
                2027,
                2,
                1,
                tzinfo=zone,
            ).timestamp(),
        }
        rule = {
            "id": 4,
            "rule_code": "DAILY",
            "name": "Daily Reminder",
            "interval_unit": "days",
            "interval_value": 1,
        }
        execution_time = time(2, 30)
        before_due = scheduler_model._expand_due_reminders(
            [item],
            [rule],
            datetime(2027, 3, 14, 15, 14, 59, tzinfo=zone),
            "America/New_York",
            execution_time,
        )
        due = scheduler_model._expand_due_reminders(
            [item],
            [rule],
            datetime(2027, 3, 14, 15, 15, tzinfo=zone),
            "America/New_York",
            execution_time,
        )

        self.assertNotIn(
            date(2027, 3, 14),
            {candidate["_scheduled_at"].date() for candidate, _ in before_due},
        )
        self.assertIn(
            date(2027, 3, 14),
            {candidate["_scheduled_at"].date() for candidate, _ in due},
        )

    def test_due_lookup_skips_email_associations_for_slack(self):
        rule = {
            "id": 3,
            "rule_code": "EXPIRY_DAY",
            "name": "On Expiry Date",
            "interval_unit": "days",
            "interval_value": 0,
        }
        item = {
            "item_record_id": 11,
            "company_id": 3,
            "expiry_date": datetime(2026, 12, 3, 13, 0),
        }
        cursor = EmailAssociationGuardCursor([
            [item],
            [{"channel": "slack", "enabled": 1, "body": "expiry"}],
        ])

        items, _rules, _templates, _due = scheduler_model._get_due_reminders(
            cursor,
            datetime(2026, 12, 3, 13, 0),
            "America/New_York",
            include_email_recipients=False,
        )

        self.assertEqual(items, [item])
        self.assertEqual(len(cursor.queries), 6)

    def test_slack_due_selection_excludes_occurrences_before_item_creation(self):
        zone = ZoneInfo("America/New_York")
        created_at = datetime(2026, 12, 3, 13, 0, 10, tzinfo=zone)
        item = {
            "item_record_id": 11,
            "expiry_date": datetime(2026, 12, 3, 13, 0, 11),
            "created_at_timestamp": created_at.timestamp(),
        }
        rules = [
            {
                "id": 2,
                "rule_code": "DAILY",
                "name": "Daily Reminder",
                "interval_unit": "days",
                "interval_value": 1,
            },
            {
                "id": 3,
                "rule_code": "EXPIRY_DAY",
                "name": "On Expiry Date",
                "interval_unit": "days",
                "interval_value": 0,
            },
        ]
        cursor = QuerySequenceCursor([
            [item],
            [{"channel": "slack", "enabled": 1, "body": "expiry"}],
        ])

        due = scheduler_model._get_due_reminders(
            cursor,
            created_at.replace(tzinfo=None),
            "America/New_York",
            execution_time=time(13, 0, 20),
        )[3]

        codes = [rule["rule_code"] for _, rule in due]
        self.assertNotIn("DAILY", codes)
        self.assertNotIn("EXPIRY_DAY", codes)
        self.assertEqual(codes, [])

    def test_canonical_rules_load_without_activation_history(self):
        cursor = QuerySequenceCursor([])

        rules = scheduler_model._load_supported_reminder_rules(cursor)

        self.assertEqual(
            {rule["rule_code"] for rule in rules},
            {
                "6_MONTHS",
                "5_MONTHS",
                "4_MONTHS",
                "3_MONTHS",
                "2_MONTHS",
                "1_MONTH",
                "DAILY",
                "EXPIRY_DAY",
            },
        )
        self.assertEqual(len(rules), 8)
        self.assertNotIn(
            "reminder_rule_activation",
            " ".join(cursor.queries),
        )

    def test_canonical_rule_catalog_rejects_a_missing_definition(self):
        class MissingRuleCursor(QuerySequenceCursor):
            def execute(self, query, params=()):
                super().execute(query, params)
                if "from reminder_rules" in " ".join(query.lower().split()):
                    self.result = self.result[:-1]

        with self.assertRaisesRegex(RuntimeError, "EXPIRY_DAY"):
            scheduler_model._load_supported_reminder_rules(
                MissingRuleCursor([])
            )

    def test_item_configuration_change_skips_reserved_slack_delivery(self):
        reason = "Notification cancelled because the item rule was removed."
        with patch.object(
            scheduler_model,
            "_get_item_configuration_delivery_error",
            return_value={
                "code": "item_configuration_changed",
                "detail": reason,
            },
        ):
            result, cursor, send = self.run_scheduler()

        self.assertEqual(cursor.records_created[0]["status"], "skipped")
        self.assertEqual(cursor.records_created[0]["error_message"], reason)
        self.assertEqual(result["successfulNotifications"], 0)
        self.assertEqual(result["skippedReminders"][0]["reason"], reason)
        send.assert_not_called()

    def test_item_configuration_change_skips_slack_retry(self):
        existing = {
            "id": 42,
            "status": "retrying",
            "renewal_cycle_id": "cycle-1",
            "retry_count": 1,
            "attempt_records": [{
                "reminder_log_id": 42,
                "attempt_number": 1,
                "status": "failed",
                "attempted_at": datetime(2026, 12, 1, 8, 54),
                "error_message": "Slack API request timed out.",
            }],
        }
        candidate = retry_reminder(
            existing=existing,
            attempted_at=datetime(2026, 12, 1, 8, 54),
        )
        reason = "Delivery cancelled because the rule is no longer selected."
        with patch.object(
            scheduler_model,
            "_get_item_configuration_delivery_error",
            return_value={
                "code": "item_configuration_changed",
                "detail": reason,
            },
        ):
            result, cursor, send = self.run_scheduler(
                existing=existing,
                retry_candidates=[candidate],
                run_type="automatic",
                include_new_due=False,
            )

        self.assertEqual(existing["status"], "skipped")
        self.assertEqual(cursor.attempt_records[-1]["status"], "skipped")
        self.assertEqual(result["successfulNotifications"], 0)
        send.assert_not_called()

    def test_daily_occurrence_after_item_creation_is_delivered_without_global_history(self):
        zone = ZoneInfo("America/New_York")
        created_at = datetime(2026, 12, 23, 10, 23, tzinfo=zone)
        now = datetime(2026, 12, 24, 10, 0, tzinfo=zone)
        items, _, _, _ = due_reminders(
            expiry_date=datetime(2027, 1, 10, 9, 0),
            created_at=created_at,
        )
        daily_rule = {
            "id": 7,
            "rule_code": "DAILY",
            "name": "Daily Reminder",
            "interval_unit": "days",
            "interval_value": 1,
        }
        items[0]["reminder_rule_ids"] = {daily_rule["id"]}
        expanded = scheduler_model._expand_due_reminders(
            items,
            [daily_rule],
            now,
            "America/New_York",
            time(9, 0),
        )
        due = scheduler_model._filter_due_before_item_schedule_established(
            expanded,
            "America/New_York",
        )

        self.assertEqual(
            [item["_scheduled_at"].date() for item, _ in due],
            [date(2026, 12, 24)],
        )
        result, cursor, send = self.run_scheduler(
            run_type="automatic",
            now=now,
            expiry_date=datetime(2027, 1, 10, 9, 0),
            created_at=created_at,
            due_items=due,
        )
        self.assertEqual(result["successfulNotifications"], 1)
        self.assertEqual(
            cursor.records_created[0]["scheduled_date"],
            date(2026, 12, 24),
        )
        send.assert_called_once()

    def test_failure_records_provider_reason_and_is_not_reported_as_sent(self):
        result, cursor, send = self.run_scheduler(
            send_result={
                "success": False,
                "error": {
                    "code": "channel_not_found",
                    "detail": "Slack rejected the message (channel_not_found).",
                },
                "provider_message_id": None,
                "channel": "C123",
            },
        )
        self.assertEqual(result["successfulNotifications"], 0)
        self.assertEqual(result["failedNotifications"], 1)
        self.assertEqual(cursor.records_created[0]["status"], "failed")
        self.assertEqual(
            cursor.records_created[0]["error_message"],
            "Slack rejected the message (channel_not_found).",
        )
        send.assert_called_once()

    def test_transient_failure_is_logged_and_scheduled_for_retry(self):
        result, cursor, _send = self.run_scheduler(
            send_result={
                "success": False,
                "error": {
                    "code": "timeout",
                    "detail": "Slack API request timed out.",
                },
                "provider_message_id": None,
                "channel": "C123",
            },
        )
        self.assertEqual(result["retryScheduled"], 1)
        self.assertEqual(cursor.records_created[0]["status"], "retrying")
        self.assertEqual(cursor.records_created[0]["retry_count"], 1)

    def test_worker_restart_recovers_crash_after_reservation_without_redelivery(self):
        started = datetime(
            2026, 12, 1, 9, 0, 1, tzinfo=ZoneInfo("America/New_York")
        )
        restarted = started + timedelta(minutes=3)
        cursor = FakeCursor()
        connection = FakeConnection(cursor)

        with patch.dict(os.environ, {
            "SLACK_ENABLED": "true",
            "SLACK_BOT_TOKEN": "xoxb-fake-test-token",
            "SLACK_DEFAULT_CHANNEL": "CDEFAULT",
            "SLACK_COMPANY_NAME": "Test Company",
        }):
            with patch.object(
                scheduler_model,
                "_get_connection",
                return_value=connection,
            ):
                with patch.object(
                    scheduler_model,
                    "_get_due_reminders",
                    return_value=due_reminders(
                        expiry_date=datetime(2026, 12, 1, 9, 0, 1)
                    ),
                ):
                    with patch.object(
                        scheduler_model,
                        "send_slack_message",
                        side_effect=RuntimeError("simulated worker crash"),
                    ) as crashed_send:
                        with self.assertRaisesRegex(
                            RuntimeError, "simulated worker crash"
                        ):
                            scheduler_model.run_slack_scheduler(
                                None,
                                now=started,
                                run_type="automatic",
                            )

                    self.assertEqual(cursor.records_created[0]["status"], "pending")
                    self.assertEqual(cursor.run_records[0]["status"], "running")
                    crashed_send.assert_called_once()

                    with patch.object(
                        scheduler_model,
                        "send_slack_message",
                    ) as restart_send:
                        result = scheduler_model.run_slack_scheduler(
                            None,
                            now=restarted,
                            run_type="automatic",
                            include_new_due=False,
                            include_retries=False,
                        )

                    self.assertEqual(result["recoveredPending"], 1)
                    self.assertEqual(result["failedNotifications"], 1)
                    self.assertEqual(result["notificationsProcessed"], 1)
                    self.assertEqual(cursor.records_created[0]["status"], "failed")
                    self.assertIn(
                        "outcome is unknown",
                        cursor.records_created[0]["error_message"],
                    )
                    self.assertEqual(cursor.run_records[0]["status"], "failed")
                    restart_send.assert_not_called()

                    with patch.object(
                        scheduler_model,
                        "send_slack_message",
                    ) as subsequent_send:
                        subsequent_result = scheduler_model.run_slack_scheduler(
                            None,
                            now=restarted + timedelta(minutes=1),
                            run_type="automatic",
                            include_new_due=False,
                            include_retries=False,
                        )

                    self.assertIsNone(subsequent_result)
                    subsequent_send.assert_not_called()

    def test_recent_pending_attempt_is_not_reconciled(self):
        now = datetime(
            2026, 12, 1, 9, 0, 30, tzinfo=ZoneInfo("America/New_York")
        )
        pending = {
            "reminder_log_id": 42,
            "scheduler_run_id": 76,
            "retry_count": 0,
            "timezone_snapshot": "America/New_York",
            "attempt_number": 1,
            "attempted_at": datetime(2026, 12, 1, 9, 0),
            "run_timezone_snapshot": "America/New_York",
            "status": "pending",
            "attempt_status": "pending",
            "run_status": "running",
        }
        result, cursor, send = self.run_scheduler(
            stale_pending=[pending],
            run_type="automatic",
            include_new_due=False,
            now=now,
        )

        self.assertIsNone(result)
        self.assertEqual(cursor.existing["status"], "pending")
        self.assertEqual(pending["run_status"], "running")
        send.assert_not_called()

    def test_prestartup_pending_slack_is_skipped_during_recovery(self):
        pending = {
            "reminder_log_id": 42,
            "scheduler_run_id": 76,
            "retry_count": 0,
            "timezone_snapshot": "America/New_York",
            "run_timezone_snapshot": "America/New_York",
            "run_status": "running",
            "attempt_id": 920,
            "attempt_number": 1,
            "attempted_at": datetime(2026, 12, 1, 8, 50),
            "scheduled_date": date(2026, 12, 1),
            "scheduled_time": time(8, 0),
        }
        cursor = FakeCursor(stale_pending=[pending])
        cursor.attempt_records = [{
            "id": 920,
            "reminder_log_id": 42,
            "attempt_number": 1,
            "status": "pending",
        }]

        recovered = scheduler_model._recover_stale_pending_reminders(
            cursor,
            datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc),
            startup_at=datetime(
                2026, 12, 1, 9, 0, 1, tzinfo=ZoneInfo("America/New_York")
            ),
        )

        self.assertEqual(recovered, {"count": 1, "failed": 0})
        self.assertEqual(cursor.existing["status"], "skipped")
        self.assertEqual(
            cursor.existing["error_message"],
            scheduler_model.PRE_STARTUP_REMINDER_SKIP_REASON,
        )
        self.assertEqual(cursor.attempt_records[0]["status"], "failed")
        self.assertEqual(cursor.run_records[0]["status"], "completed")

    def test_retry_waits_five_minutes_then_succeeds(self):
        existing = {
            "id": 42,
            "status": "retrying",
            "renewal_cycle_id": "cycle-1",
            "retry_count": 1,
            "attempt_records": [{
                "reminder_log_id": 42,
                "attempt_number": 1,
                "status": "failed",
                "attempted_at": datetime(2026, 12, 1, 8, 56),
                "error_message": "Slack API request timed out.",
            }],
        }
        candidate = retry_reminder(
            existing=existing,
            attempted_at=datetime(2026, 12, 1, 8, 56),
        )
        not_due, _cursor, send = self.run_scheduler(
            existing=existing,
            retry_candidates=[candidate],
            now=datetime(
                2026, 12, 1, 9, 0,
                tzinfo=ZoneInfo("America/New_York"),
            ),
        )
        self.assertEqual(not_due["notificationsProcessed"], 0)
        send.assert_not_called()

        result, cursor, send = self.run_scheduler(
            existing=existing,
            retry_candidates=[candidate],
            run_type="automatic",
            now=datetime(
                2026, 12, 1, 9, 1,
                tzinfo=ZoneInfo("America/New_York"),
            ),
        )
        self.assertEqual(result["successfulNotifications"], 1)
        self.assertEqual(result["failedNotifications"], 0)
        self.assertEqual(existing["status"], "sent")
        self.assertEqual(existing["retry_count"], 2)
        self.assertEqual(len(cursor.attempt_records), 2)
        self.assertEqual(cursor.attempt_records[1]["status"], "sent")
        self.assertEqual(
            send.call_args.args[0]["slack_channel"],
            "C123",
        )
        self.assertEqual(
            send.call_args.args[1],
            "NextGen Solutions Corporation: Certificate expires 12/01/2026",
        )
        send.assert_called_once()

    def test_retry_uses_the_effective_slack_destination(self):
        destinations = (
            ("individual channel", "CINDIVIDUAL", None, "CDEFAULT"),
            ("individual user ID", "", "U123", "CDEFAULT"),
            ("default fallback", "", None, "CDEFAULT"),
        )
        for label, channel, user_id, default_channel in destinations:
            with self.subTest(destination=label):
                existing = {
                    "id": 42,
                    "status": "retrying",
                    "renewal_cycle_id": "cycle-1",
                    "retry_count": 1,
                    "attempt_records": [{
                        "reminder_log_id": 42,
                        "attempt_number": 1,
                        "status": "failed",
                        "attempted_at": datetime(2026, 12, 1, 8, 54),
                    }],
                }
                candidate = retry_reminder(
                    existing=existing,
                    attempted_at=datetime(2026, 12, 1, 8, 54),
                    slack_channel=channel,
                    slack_user_id=user_id,
                )
                expected_destination = channel or user_id or default_channel
                _result, _cursor, send = self.run_scheduler(
                    existing=existing,
                    retry_candidates=[candidate],
                    default_channel=default_channel,
                    now=datetime(
                        2026,
                        12,
                        1,
                        9,
                        0,
                        tzinfo=ZoneInfo("America/New_York"),
                    ),
                )

                self.assertEqual(
                    send.call_args.args[0]["slack_channel"],
                    expected_destination,
                )

    def test_retry_stops_when_recorded_recipient_is_inactive(self):
        existing = {
            "id": 42,
            "status": "retrying",
            "renewal_cycle_id": "cycle-1",
            "retry_count": 1,
            "attempt_records": [{
                "reminder_log_id": 42,
                "attempt_number": 1,
                "status": "failed",
                "attempted_at": datetime(2026, 12, 1, 8, 54),
                "error_message": "Slack API request timed out.",
            }],
        }
        candidate = retry_reminder(
            existing=existing,
            attempted_at=datetime(2026, 12, 1, 8, 54),
            recipient_status="inactive",
        )
        result, _cursor, send = self.run_scheduler(
            existing=existing,
            retry_candidates=[candidate],
        )

        self.assertEqual(existing["status"], "failed")
        self.assertEqual(result["successfulNotifications"], 0)
        send.assert_not_called()

    def test_failure_after_prior_attempt_remains_failed_and_retries(self):
        existing = {
            "id": 42,
            "status": "retrying",
            "renewal_cycle_id": "cycle-1",
            "retry_count": 3,
            "attempt_records": [{
                "reminder_log_id": 42,
                "attempt_number": 3,
                "status": "failed",
                "attempted_at": datetime(2026, 12, 1, 8, 54),
                "error_message": "Slack API request timed out.",
            }],
        }
        candidate = retry_reminder(
            existing=existing,
            attempted_at=datetime(2026, 12, 1, 8, 54),
        )
        result, cursor, send = self.run_scheduler(
            existing=existing,
            retry_candidates=[candidate],
            send_result={
                "success": False,
                "error": {
                    "code": "timeout",
                    "detail": "Slack API request timed out.",
                },
                "provider_message_id": None,
                "channel": "C123",
            },
        )
        self.assertEqual(result["retryScheduled"], 0)
        self.assertEqual(result["failedNotifications"], 1)
        self.assertEqual(existing["status"], "failed")
        self.assertEqual(existing["retry_count"], 4)
        self.assertEqual(len(cursor.attempt_records), 2)
        send.assert_called_once()

    def test_company_item_recipient_sends_without_an_employee(self):
        result, cursor, send = self.run_scheduler(
            employee_id=None,
            recipient_id=None,
        )
        self.assertEqual(result["successfulNotifications"], 1)
        self.assertEqual(result["failedNotifications"], 0)
        self.assertEqual(
            cursor.records_created[0]["message_snapshot"],
            "NextGen Solutions Corporation: Certificate expires 12/01/2026 09:00:01",
        )
        self.assertIsNone(cursor.records_created[0]["employee_id"])
        self.assertEqual(cursor.records_created[0]["recipient_id"], 8)
        send.assert_called_once()

    def test_inactive_company_item_recipient_is_not_sent(self):
        result, cursor, send = self.run_scheduler(
            slack_recipient_status="inactive",
            run_type="automatic",
            expiry_date=datetime(2026, 12, 1, 9, 0, 1),
            now=datetime(
                2026, 12, 1, 9, 0, 1, tzinfo=ZoneInfo("America/New_York")
            ),
        )
        self.assertEqual(result["successfulNotifications"], 0)
        self.assertEqual(cursor.records_created[0]["status"], "skipped")
        self.assertIn("No active recipient", result["skippedReminders"][0]["reason"])
        send.assert_not_called()

    def test_slack_skip_activity_persists_safe_diagnostics(self):
        with patch.dict(os.environ, {"SLACK_DEFAULT_CHANNEL": ""}):
            result, cursor, send = self.run_scheduler(
                slack_channel=" ",
                run_type="automatic",
                default_channel="",
                expiry_date=datetime(2026, 12, 1, 9, 0, 1),
                now=datetime(
                    2026, 12, 1, 9, 0, 1, tzinfo=ZoneInfo("America/New_York")
                ),
            )
        self.assertEqual(result["successfulNotifications"], 0)
        run_activity = {}
        for params in cursor.activity_records:
            try:
                details = json.loads(params[-1])
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if details.get("delivery_channel") == "slack":
                run_activity = details
                break
        self.assertIn("catch_up_window_minutes", run_activity)
        self.assertIn("skipped_reasons", run_activity)
        self.assertIn("skipped_reminders", run_activity)
        self.assertIn("skipped_categories", run_activity)
        send.assert_not_called()

    def test_slack_disabled_for_company_item_recipient_is_not_sent(self):
        result, cursor, send = self.run_scheduler(
            slack_recipient_enabled=0,
            run_type="automatic",
            expiry_date=datetime(2026, 12, 1, 9, 0, 1),
            now=datetime(
                2026, 12, 1, 9, 0, 1, tzinfo=ZoneInfo("America/New_York")
            ),
        )
        self.assertEqual(result["successfulNotifications"], 0)
        self.assertEqual(cursor.records_created[0]["status"], "skipped")
        self.assertIn("Slack is disabled", result["skippedReminders"][0]["reason"])
        send.assert_not_called()

    def test_default_channel_fallback_sends_to_configured_channel(self):
        with patch.dict(
            os.environ,
            {
                "SLACK_ENABLED": "true",
                "SLACK_DEFAULT_CHANNEL": "CDEFAULT",
            },
        ):
            result, cursor, send = self.run_scheduler(
                slack_channel="",
                run_type="automatic",
                expiry_date=datetime(2026, 12, 1, 9, 0, 1),
                now=datetime(
                    2026, 12, 1, 9, 0, 1, tzinfo=ZoneInfo("America/New_York")
                ),
            )
        self.assertEqual(result["successfulNotifications"], 1)
        send.assert_called_once()
        self.assertEqual(
            send.call_args.args[0]["slack_channel"],
            "CDEFAULT",
        )

    def test_default_channel_makes_recipient_eligible(self):
        with patch.dict(
            os.environ,
            {"SLACK_ENABLED": "true", "SLACK_DEFAULT_CHANNEL": "CDEFAULT"},
        ):
            reason = scheduler_model._slack_ineligibility_reason(
                {
                    "slack_recipient_id": 8,
                    "slack_recipient_status": "active",
                    "slack_recipient_enabled": True,
                    "slack_channel": "",
                },
                {"enabled": True},
                "CDEFAULT",
            )
        self.assertIsNone(reason)

    def test_individual_channel_takes_precedence_over_default(self):
        self.assertEqual(
            scheduler_model._slack_destination("CINDIVIDUAL", "CDEFAULT"),
            "CINDIVIDUAL",
        )

    def test_slack_user_id_is_used_when_individual_channel_is_missing(self):
        result, _cursor, send = self.run_scheduler(
            slack_channel="",
            slack_user_id="U123",
        )

        self.assertEqual(result["successfulNotifications"], 1)
        self.assertEqual(
            send.call_args.args[0]["slack_channel"],
            "U123",
        )

    def test_slack_retry_reservation_stores_the_effective_destination(self):
        destinations = (
            ("individual channel", "CINDIVIDUAL", None, "CDEFAULT"),
            ("individual user ID", "", "U123", "CDEFAULT"),
            ("default fallback", "", None, "CDEFAULT"),
        )
        for label, channel, user_id, default_channel in destinations:
            with self.subTest(destination=label):
                existing = {
                    "id": 42,
                    "status": "retrying",
                    "retry_count": 1,
                    "recipient_snapshot": "previous",
                    "attempt_records": [],
                }
                candidate = {
                    "reminder_log_id": 42,
                    "retry_count": 1,
                    "slack_channel": channel,
                    "slack_user_id": user_id,
                }
                cursor = FakeCursor(existing=existing)

                reservation, reason = scheduler_model._reserve_slack_retry(
                    cursor,
                    candidate,
                    77,
                    datetime(2026, 12, 1, 9, 0),
                    default_channel,
                )

                self.assertIsNone(reason)
                self.assertIsNotNone(reservation)
                self.assertEqual(
                    existing["recipient_snapshot"],
                    channel or user_id or default_channel,
                )

    def test_missing_channel_and_default_is_not_sent(self):
        reason = scheduler_model._slack_ineligibility_reason(
            {
                "slack_recipient_id": 8,
                "slack_recipient_status": "active",
                "slack_recipient_enabled": True,
                "slack_channel": "",
            },
            {"enabled": True},
            "",
        )
        self.assertIn("no configured Slack channel", reason)

    def test_missing_recipient_channel_is_not_sent(self):
        with patch.dict(os.environ, {"SLACK_DEFAULT_CHANNEL": ""}):
            result, cursor, send = self.run_scheduler(
                slack_channel="  ",
                run_type="automatic",
                default_channel="",
                expiry_date=datetime(2026, 12, 1, 9, 0, 1),
                now=datetime(
                    2026, 12, 1, 9, 0, 1, tzinfo=ZoneInfo("America/New_York")
                ),
            )
        self.assertEqual(result["successfulNotifications"], 0)
        self.assertEqual(cursor.records_created[0]["status"], "skipped")
        self.assertIn(
            "no configured Slack channel",
            result["skippedReminders"][0]["reason"],
        )
        send.assert_not_called()

    def test_company_item_mismatch_does_not_resolve_a_recipient(self):
        result, cursor, send = self.run_scheduler(
            slack_recipient_status=None,
            slack_recipient_enabled=0,
            slack_channel=None,
            slack_recipient_id=None,
            run_type="automatic",
            expiry_date=datetime(2026, 12, 1, 9, 0, 1),
            now=datetime(
                2026, 12, 1, 9, 0, 1, tzinfo=ZoneInfo("America/New_York")
            ),
        )
        self.assertEqual(result["successfulNotifications"], 0)
        self.assertEqual(cursor.records_created[0]["status"], "skipped")
        self.assertIn("No active recipient", result["skippedReminders"][0]["reason"])
        send.assert_not_called()

    def test_upcoming_preview_uses_company_item_recipient(self):
        fake_cursor = UpcomingCursor()
        with patch.object(
            scheduler_model,
            "_get_connection",
            return_value=UpcomingConnection(fake_cursor),
        ):
            result = scheduler_model.get_upcoming_reminders({
                "page": 1,
                "page_size": 10,
                "item_record_id": None,
                "rule_code": None,
                "start_date": None,
                "end_date": None,
                "search": "",
                "channel": "slack",
            })

        self.assertEqual(result["total"], 1)
        self.assertEqual(result["records"][0]["channels"], ["slack"])
        self.assertEqual(result["records"][0]["timezone"], "America/New_York")
        self.assertIn("sr.company_id = i.company_id", fake_cursor.item_query)
        self.assertIn("sr.selected_item_record_id = i.id", fake_cursor.item_query)
        self.assertNotIn("c.slack_channel", fake_cursor.item_query)
        self.assertNotIn(
            "reminder_rule_activation",
            " ".join(fake_cursor.queries),
        )

    def test_due_and_retry_queries_match_the_company_item_recipient(self):
        due_cursor = QuerySequenceCursor([[], []])
        scheduler_model._get_due_reminders(
            due_cursor,
            date(2026, 12, 1),
            "America/New_York",
        )
        due_query = next(
            query for query in due_cursor.queries if "from items as i" in query
        )
        self.assertIn("sr.company_id = i.company_id", due_query)
        self.assertIn("sr.selected_item_record_id = i.id", due_query)
        self.assertIn("sr.slack_channel", due_query)
        self.assertIn(
            "expiry_schedule_changed_timestamp",
            due_query,
        )

        retry_cursor = QuerySequenceCursor([[]])
        scheduler_model._get_slack_retry_candidates(retry_cursor)
        retry_query = retry_cursor.queries[0]
        self.assertIn(
            "expiry_schedule_changed_timestamp",
            retry_query,
        )
        self.assertIn("r.id = rl.recipient_id", retry_query)
        self.assertIn("r.company_id = i.company_id", retry_query)
        self.assertIn("r.id = rl.recipient_id", retry_query)
        self.assertIn("r.company_id = i.company_id", retry_query)
        self.assertIn("successful_attempt.status in ('sent', 'delivered')", retry_query)

    def test_due_item_discovery_uses_bounded_offset_pages(self):
        cursor = QuerySequenceCursor([[], []])
        scheduler_model._get_due_reminders(
            cursor,
            datetime(2026, 12, 1, 9, 0),
            "America/New_York",
            include_email_recipients=False,
            item_offset=100,
            item_batch_size=100,
        )

        item_query = next(
            query for query in cursor.queries if "from items as i" in query
        )
        self.assertIn("limit %s offset %s", item_query)
        self.assertIn("order by page.expiry_date desc, page.id", item_query)

    def test_safe_processing_records_matched_recipient_without_sending(self):
        items, rules, templates, due = due_reminders(
            employee_id=None,
            recipient_id=None,
        )
        items[0]["recipient_email_enabled"] = 0
        items[0]["sms_enabled"] = 0
        fake_cursor = FakeCursor()
        with patch.object(
            scheduler_model,
            "_get_connection",
            return_value=FakeConnection(fake_cursor),
        ):
            with patch.object(
                scheduler_model,
                "_get_due_reminders",
                return_value=(items, rules, templates, due),
            ):
                with patch.object(
                    scheduler_model,
                    "send_slack_message",
                ) as send:
                    result = scheduler_model.run_safe_scheduler(
                        7,
                        now=datetime(
                            2026,
                            12,
                            1,
                            9,
                            0,
                            tzinfo=ZoneInfo("America/New_York"),
                        ),
                    )

        self.assertEqual(result["notificationsProcessed"], 2)
        slack_record = next(
            row for row in fake_cursor.records_created
            if row["channel"] == "slack"
        )
        self.assertEqual(slack_record["status"], "scheduled")
        send.assert_not_called()

    def test_safe_processing_uses_effective_slack_destination(self):
        cases = (
            ("individual channel", "CINDIVIDUAL", None, "CDEFAULT", 0),
            ("individual user ID", "", "U123", "CDEFAULT", 0),
            ("default fallback", "", None, "CDEFAULT", 0),
            ("no destination", "", None, "", 1),
        )
        for label, channel, user_id, default_channel, expected_no_channel in cases:
            with self.subTest(destination=label):
                items, rules, templates, due = due_reminders(
                    slack_channel=channel,
                    slack_user_id=user_id,
                )
                items[0]["recipient_email_enabled"] = 0
                items[0]["sms_enabled"] = 0
                fake_cursor = FakeCursor()
                with patch.dict(
                    os.environ,
                    {
                        "SLACK_ENABLED": "true",
                        "SLACK_BOT_TOKEN": "xoxb-fake-test-token",
                        "SLACK_DEFAULT_CHANNEL": default_channel,
                    },
                ):
                    with patch.object(
                        scheduler_model,
                        "_get_connection",
                        return_value=FakeConnection(fake_cursor),
                    ):
                        with patch.object(
                            scheduler_model,
                            "_get_due_reminders",
                            return_value=(items, rules, templates, due),
                        ):
                            result = scheduler_model.run_safe_scheduler(
                                7,
                                now=datetime(
                                    2026,
                                    12,
                                    1,
                                    9,
                                    0,
                                    tzinfo=ZoneInfo("America/New_York"),
                                ),
                            )

                activity_details = json.loads(fake_cursor.activity_records[-1][-1])
                self.assertEqual(
                    activity_details["no_enabled_channel"],
                    expected_no_channel,
                )
                self.assertEqual(result["notificationsProcessed"], 2)

    def test_processing_status_writer_rejects_unsupported_status(self):
        cursor = FakeCursor()
        item = {"item_record_id": 11}
        rule = {"id": 3}

        with self.assertRaises(ValueError):
            scheduler_model._record_slack_processing_status(
                cursor,
                run_id=7,
                item=item,
                rule=rule,
                scheduled_at=datetime(2026, 12, 1, 9, 0),
                timezone_name="America/New_York",
                cycle_id="cycle-1",
                status="pending",
                reason="Not eligible.",
            )

        self.assertEqual(cursor.queries, [])
        self.assertEqual(cursor.records_created, [])

    def test_safe_processing_persists_ineligible_slack_cycle(self):
        items, rules, templates, due = due_reminders(
            employee_id=None,
            recipient_id=None,
            slack_recipient_id=None,
            slack_recipient_status=None,
        )
        items[0]["recipient_email_enabled"] = 0
        items[0]["sms_enabled"] = 0
        fake_cursor = FakeCursor()
        with patch.object(
            scheduler_model,
            "_get_connection",
            return_value=FakeConnection(fake_cursor),
        ):
            with patch.object(
                scheduler_model,
                "_get_due_reminders",
                return_value=(items, rules, templates, due),
            ):
                with patch.object(scheduler_model, "send_slack_message") as send:
                    result = scheduler_model.run_safe_scheduler(
                        7,
                        now=datetime(
                            2026,
                            12,
                            1,
                            9,
                            0,
                            tzinfo=ZoneInfo("America/New_York"),
                        ),
                    )

        self.assertEqual(result["notificationsProcessed"], 2)
        self.assertNotIn("skippedRecords", result)
        self.assertIn("No active recipient", result["skippedReminders"][0]["reason"])
        self.assertIn("No active recipient", result["message"])
        slack_record = next(
            row for row in fake_cursor.records_created
            if row["channel"] == "slack"
        )
        self.assertEqual(slack_record["status"], "skipped")
        send.assert_not_called()

    def test_safe_processing_does_not_persist_precreation_occurrences(self):
        zone = ZoneInfo("America/New_York")
        items, rules, templates, due = due_reminders(
            expiry_date=datetime(2026, 12, 1, 17, 1),
            created_at=datetime(2026, 12, 1, 17, 2, tzinfo=zone),
        )
        fake_cursor = FakeCursor()
        with patch.object(
            scheduler_model,
            "_get_connection",
            return_value=FakeConnection(fake_cursor),
        ):
            with patch.object(
                scheduler_model,
                "_get_due_reminders",
                return_value=(items, rules, templates, due),
            ):
                result = scheduler_model.run_safe_scheduler(
                    7,
                    now=datetime(2026, 12, 1, 17, 3, tzinfo=zone),
                )

        self.assertEqual(fake_cursor.records_created, [])
        self.assertEqual(result["notificationsProcessed"], 0)

    def test_safe_processing_keeps_email_and_slack_statuses_independent(self):
        items, rules, templates, due = due_reminders()
        items[0].update({
            "email_recipient_id": 19,
            "email_recipient_status": "active",
            "email_recipient_enabled": False,
            "email_recipient_addresses": ["recipient@example.com"],
            "email_recipient_email": "recipient@example.com",
        })
        fake_cursor = FakeCursor()
        with patch.object(
            scheduler_model,
            "_get_connection",
            return_value=FakeConnection(fake_cursor),
        ):
            with patch.object(
                scheduler_model,
                "_get_due_reminders",
                return_value=(items, rules, templates, due),
            ):
                scheduler_model.run_safe_scheduler(
                    7,
                    now=datetime(
                        2026,
                        12,
                        1,
                        9,
                        0,
                        1,
                        tzinfo=ZoneInfo("America/New_York"),
                    ),
                )

        statuses_by_channel = {
            record["channel"]: record["status"]
            for record in fake_cursor.records_created
        }
        self.assertEqual(statuses_by_channel, {
            "email": "skipped",
            "slack": "scheduled",
        })

    def test_historical_daily_skip_does_not_skip_later_daily_occurrence(self):
        zone = ZoneInfo("America/New_York")
        created_at = datetime(2026, 12, 22, 12, 57, tzinfo=zone)
        items, _rules, templates, _due = due_reminders(
            expiry_date=datetime(2026, 12, 31, 13, 0),
            created_at=created_at,
        )
        item = items[0]
        item.update({
            "email_recipient_id": 19,
            "email_recipient_status": "active",
            "email_recipient_enabled": True,
            "email_recipient_addresses": ["recipient@example.com"],
            "email_recipient_email": "recipient@example.com",
        })
        daily_rule = {
            "id": 4,
            "rule_code": "DAILY",
            "name": "Daily Reminder",
            "interval_unit": "days",
            "interval_value": 1,
        }
        three_month_rule = {
            "id": 1,
            "rule_code": "3_MONTHS",
            "name": "3 Months Before",
            "interval_unit": "months",
            "interval_value": 3,
        }
        first_now = datetime(2026, 12, 22, 13, 1, tzinfo=zone)
        next_day_now = datetime(2026, 12, 23, 13, 1, tzinfo=zone)
        first_due = scheduler_model._expand_due_reminders(
            [item],
            [three_month_rule, daily_rule],
            first_now,
            "America/New_York",
        )
        next_day_due = scheduler_model._expand_due_reminders(
            [item],
            [three_month_rule, daily_rule],
            next_day_now,
            "America/New_York",
        )
        cursor = FakeCursor(app_email_enabled=1)
        with patch.object(
            scheduler_model,
            "_get_connection",
            return_value=FakeConnection(cursor),
        ):
            with patch.object(
                scheduler_model,
                "_get_due_reminders",
                side_effect=[
                    (
                        items,
                        [three_month_rule, daily_rule],
                        templates,
                        first_due,
                    ),
                    (
                        items,
                        [three_month_rule, daily_rule],
                        templates,
                        next_day_due,
                    ),
                ],
            ):
                first_result = scheduler_model.run_safe_scheduler(
                    7,
                    now=first_now,
                )
                self.assertFalse(any(
                    record["scheduled_date"] == date(2026, 12, 23)
                    for record in cursor.records_created
                ))
                self.assertEqual(first_result["successfulNotifications"], 0)
                scheduler_model.run_safe_scheduler(
                    7,
                    now=next_day_now,
                )

        statuses = {
            (
                record["channel"],
                record["reminder_rule_id"],
                record["scheduled_date"],
            ): record["status"]
            for record in cursor.records_created
        }
        self.assertNotIn(("slack", 1, date(2026, 9, 30)), statuses)
        historical_status = statuses.get(
            ("email", 4, date(2026, 12, 22))
        )
        self.assertNotIn(historical_status, {"sent", "delivered", "failed"})
        historical_slack_status = statuses.get(
            ("slack", 4, date(2026, 12, 22))
        )
        self.assertNotIn(
            historical_slack_status,
            {"failed", "sent", "delivered"},
        )
        self.assertEqual(
            statuses.get(("email", 4, date(2026, 12, 23))),
            "scheduled",
            (statuses, cursor.records_created),
        )
        self.assertEqual(
            statuses[("slack", 4, date(2026, 12, 23))],
            "scheduled",
        )

    def test_safe_processing_returns_paused_reminder_explanations(self):
        items, rules, templates, due = due_reminders()
        fake_cursor = FakeCursor(stop_all=True)
        with patch.object(
            scheduler_model,
            "_get_connection",
            return_value=FakeConnection(fake_cursor),
        ):
            with patch.object(
                scheduler_model,
                "_get_due_reminders",
                return_value=(items, rules, templates, due),
            ):
                result = scheduler_model.run_safe_scheduler(
                    7,
                    now=datetime(
                        2026,
                        12,
                        1,
                        9,
                        0,
                        tzinfo=ZoneInfo("America/New_York"),
                    ),
                )

        self.assertTrue(result["notificationsPaused"])
        self.assertIn("Stop All Messages", result["skippedReminders"][0]["reason"])
        self.assertIn("Stop All Messages", result["message"])
        slack_record = next(
            row for row in fake_cursor.records_created
            if row["channel"] == "slack"
        )
        self.assertEqual(slack_record["status"], "skipped")
        email_record = next(
            row for row in fake_cursor.records_created
            if row["channel"] == "email"
        )
        self.assertEqual(email_record["status"], "skipped")

    def test_safe_processing_returns_duplicate_reminder_explanation(self):
        items, rules, templates, due = due_reminders()
        fake_cursor = FakeCursor(
            existing={
                "id": 42,
                "item_record_id": 11,
                "reminder_rule_id": 3,
                "status": "sent",
                "renewal_cycle_id": "cycle-1",
            }
        )
        with patch.object(
            scheduler_model,
            "_get_connection",
            return_value=FakeConnection(fake_cursor),
        ):
            with patch.object(
                scheduler_model,
                "_get_due_reminders",
                return_value=(items, rules, templates, due),
            ):
                result = scheduler_model.run_safe_scheduler(
                    7,
                    now=datetime(
                        2026,
                        12,
                        1,
                        9,
                        0,
                        tzinfo=ZoneInfo("America/New_York"),
                    ),
                )

        self.assertEqual(result["skippedDuplicates"], 1)
        self.assertIn(
            "already exists",
            result["skippedReminders"][0]["reason"],
        )
        self.assertIn("already exists", result["message"])
        self.assertEqual(
            [row["channel"] for row in fake_cursor.records_created],
            ["email"],
        )

    def test_disabled_template_is_persisted_as_skipped(self):
        result, cursor, send = self.run_scheduler(
            template_enabled=False,
            run_type="automatic",
            expiry_date=datetime(2026, 12, 1, 9, 0, 1),
            now=datetime(
                2026, 12, 1, 9, 0, 1, tzinfo=ZoneInfo("America/New_York")
            ),
        )
        self.assertEqual(result["successfulNotifications"], 0)
        self.assertEqual(result["failedNotifications"], 0)
        self.assertIn(
            "template is disabled",
            result["skippedReminders"][0]["reason"],
        )
        self.assertEqual(cursor.records_created[0]["status"], "skipped")
        send.assert_not_called()

    def test_stop_all_messages_skips_without_sending(self):
        result, cursor, send = self.run_scheduler(stop_all=True)
        self.assertTrue(result["notificationsPaused"])
        self.assertIn("Stop All Messages", result["skippedReminders"][0]["reason"])
        self.assertEqual(cursor.records_created[0]["status"], "skipped")
        self.assertIn("Stop All Messages", cursor.records_created[0]["error_message"])
        send.assert_not_called()

    def test_slack_disabled_manual_run_refuses_database_or_delivery(self):
        with patch.dict(os.environ, {"SLACK_ENABLED": "False"}):
            with patch.object(scheduler_model, "_get_connection") as connect:
                with patch.object(scheduler_model, "send_slack_message") as send:
                    with self.assertRaises(
                        scheduler_model.SlackDeliveryDisabledError
                    ):
                        scheduler_model.run_slack_scheduler(7)
        connect.assert_not_called()
        send.assert_not_called()

    def test_slack_configuration_error_is_handled_as_missing_destination(self):
        item = {
            "slack_recipient_id": 8,
            "slack_recipient_status": "active",
            "slack_recipient_enabled": 1,
            "slack_channel": None,
            "slack_user_id": None,
        }
        with patch.object(
            scheduler_model,
            "get_slack_configuration",
            side_effect=scheduler_model.SlackConfigurationError(
                "SLACK_BOT_TOKEN is not configured."
            ),
        ):
            reason = scheduler_model._slack_ineligibility_reason(
                item,
                {"enabled": True},
            )

        self.assertIn("no configured Slack channel", reason)

    def test_safe_scheduled_record_without_attempt_is_delivered_once_in_place(self):
        existing = {
            "id": 42,
            "status": "scheduled",
            "renewal_cycle_id": "cycle-1",
        }
        result, cursor, send = self.run_scheduler(existing=existing, attempts=0)
        self.assertEqual(result["successfulNotifications"], 1)
        self.assertEqual(cursor.records_created, [])
        self.assertEqual(existing["status"], "sent")
        self.assertEqual(len(cursor.attempt_records), 1)
        send.assert_called_once()

    def test_existing_attempt_prevents_duplicate_delivery(self):
        existing = {
            "id": 42,
            "status": "sent",
            "renewal_cycle_id": "cycle-1",
        }
        result, cursor, send = self.run_scheduler(existing=existing, attempts=1)
        self.assertEqual(result["successfulNotifications"], 0)
        self.assertEqual(result["skippedDuplicates"], 1)
        self.assertEqual(
            result["skippedReminders"][0]["reason"],
            (
                "Already sent - Slack reminder has already been sent for this "
                "reminder cycle."
            ),
        )
        self.assertEqual(
            result["skippedReminders"][0]["status"],
            "Skipped - Already Sent",
        )
        self.assertEqual(cursor.attempt_records, [])
        self.assertEqual(cursor.records_created, [])
        send.assert_not_called()

    def test_daily_status_keys_distinguish_dates_and_cycles_for_slack(self):
        rule = {
            "id": 4,
            "rule_code": "DAILY",
            "interval_unit": "days",
            "interval_value": 1,
        }
        first = {
            "item_record_id": 11,
            "renewal_cycle_id": "cycle-1",
            "_scheduled_at": datetime(2026, 12, 1, 9, 0),
        }
        second = dict(
            first,
            _scheduled_at=datetime(2026, 12, 2, 9, 0),
        )
        other_cycle = dict(
            first,
            renewal_cycle_id="cycle-2",
        )

        first_key = scheduler_model._reminder_status_key(first, rule)
        second_key = scheduler_model._reminder_status_key(second, rule)
        cycle_key = scheduler_model._reminder_status_key(other_cycle, rule)

        self.assertNotEqual(first_key, second_key)
        self.assertNotEqual(first_key, cycle_key)

        current, missed = scheduler_model._partition_automatic_due_reminders(
            [(first, rule), (second, rule)],
            datetime(2026, 12, 2, 9, 0),
            {
                first_key: {
                    "status": "sent",
                    "attempt_count": 1,
                }
            },
        )
        self.assertEqual(
            [item["_scheduled_at"].date() for item, _ in current],
            [date(2026, 12, 2)],
        )
        self.assertEqual(missed, [])

    def test_slack_dynamic_daily_wording_matches_email_helper(self):
        item = {"expiry_date": datetime(2027, 12, 17, 9, 0)}
        rule = {
            "rule_code": "DAILY",
            "name": "Daily Reminder",
            "interval_unit": "days",
            "interval_value": 1,
        }
        for remaining, expected in (
            (20, "Before 20 Days"),
            (10, "Before 10 Days"),
            (2, "Before 2 Days"),
            (1, "Before 1 Day"),
            (0, "On Expiry Date"),
        ):
            scheduled = item["expiry_date"] - timedelta(days=remaining)
            wording = scheduler_model._reminder_interval_text(
                item,
                rule,
                scheduled,
                "America/New_York",
            )
            rendered = scheduler_model.render_template(
                "{reminder_interval}",
                {**item, "rule_name": wording},
                source_timezone="America/New_York",
            )
            with self.subTest(remaining=remaining):
                self.assertEqual(rendered, expected)

    def test_expiry_status_key_uses_scheduled_date_and_preserves_same_day_time(self):
        rule = {
            "id": 9,
            "rule_code": "EXPIRY_DAY",
            "interval_unit": "days",
            "interval_value": 0,
        }
        original = {
            "item_record_id": 11,
            "renewal_cycle_id": "cycle-1",
            "expiry_date": datetime(2026, 12, 23, 9, 0),
        }
        corrected = dict(
            original,
            expiry_date=datetime(2026, 12, 26, 15, 0),
        )
        same_day = dict(
            original,
            expiry_date=datetime(2026, 12, 23, 15, 0),
        )

        original_key = scheduler_model._reminder_status_key(original, rule)
        corrected_key = scheduler_model._reminder_status_key(corrected, rule)
        same_day_key = scheduler_model._reminder_status_key(same_day, rule)

        self.assertNotEqual(original_key, corrected_key)
        self.assertEqual(original_key, same_day_key)

    def test_historical_one_day_rule_keeps_legacy_key(self):
        rule = {
            "id": 2,
            "rule_code": "1_DAY",
            "interval_unit": "days",
            "interval_value": 1,
        }
        item = {
            "item_record_id": 11,
            "renewal_cycle_id": "cycle-1",
            "expiry_date": datetime(2026, 12, 2, 9, 0),
        }
        key = scheduler_model._reminder_status_key(item, rule)
        self.assertEqual(key, (11, 2, "cycle-1", date(2026, 12, 1)))

    def test_a_different_renewal_cycle_can_be_sent_independently(self):
        existing = {
            "id": 42,
            "status": "sent",
            "renewal_cycle_id": "cycle-old",
        }
        result, cursor, send = self.run_scheduler(
            existing=existing,
            attempts=1,
        )
        self.assertEqual(result["successfulNotifications"], 1)
        self.assertEqual(cursor.records_created[0]["renewal_cycle_id"], "cycle-1")
        send.assert_called_once()

    def test_a_different_item_can_send_in_the_same_renewal_cycle(self):
        existing = {
            "id": 42,
            "status": "sent",
            "item_record_id": 99,
            "renewal_cycle_id": "cycle-1",
        }
        result, cursor, send = self.run_scheduler(
            existing=existing,
            attempts=1,
        )
        self.assertEqual(result["successfulNotifications"], 1)
        self.assertEqual(cursor.records_created[0]["renewal_cycle_id"], "cycle-1")
        send.assert_called_once()

    def test_automatic_scheduler_processes_due_reminders_at_exact_expiry_clock(self):
        early_result, _cursor, early_send = self.run_scheduler(
            run_type="automatic",
            expiry_date=datetime(2026, 12, 1, 8, 59),
            now=datetime(
                2026,
                12,
                1,
                8,
                58,
                59,
                tzinfo=ZoneInfo("America/New_York"),
            ),
        )
        self.assertIsNone(early_result)
        early_send.assert_not_called()

        result, cursor, send = self.run_scheduler(
            run_type="automatic",
            expiry_date=datetime(2026, 12, 1, 9, 0, 1),
        )
        self.assertEqual(result["executionType"], "Automatic Slack Delivery")
        self.assertEqual(cursor.run_records[0]["run_type"], "automatic")
        self.assertEqual(result["successfulNotifications"], 1)
        send.assert_called_once()

    def test_automatic_scheduler_processes_due_reminders_at_arbitrary_time(self):
        result, cursor, send = self.run_scheduler(
            run_type="automatic",
            expiry_date=datetime(2026, 12, 3, 9, 0, 1),
            now=datetime(
                2026,
                12,
                3,
                9,
                0,
                1,
                tzinfo=ZoneInfo("America/New_York"),
            ),
        )

        self.assertEqual(result["successfulNotifications"], 1)
        self.assertEqual(
            cursor.run_records[0]["params"][1],
            datetime(2026, 12, 3, 9, 0, 1),
        )
        send.assert_called_once()

    def test_automatic_scheduler_interprets_summer_time_in_new_york(self):
        result, cursor, send = self.run_scheduler(
            run_type="automatic",
            expiry_date=datetime(2026, 7, 3, 9, 0, 1),
            created_at=datetime(
                2026,
                1,
                1,
                tzinfo=ZoneInfo("America/New_York"),
            ),
            now=datetime(2026, 7, 3, 13, 0, 1, tzinfo=timezone.utc),
        )

        self.assertEqual(result["successfulNotifications"], 1)
        self.assertEqual(
            cursor.run_records[0]["params"][1],
            datetime(2026, 7, 3, 9, 0, 1),
        )
        send.assert_called_once()

    def test_automatic_scheduler_does_not_suppress_due_processing_after_a_run(self):
        result, cursor, send = self.run_scheduler(
            run_type="automatic",
            completed_today=1,
            expiry_date=datetime(2026, 12, 1, 9, 0, 1),
        )
        self.assertEqual(result["successfulNotifications"], 1)
        self.assertEqual(cursor.run_records[0]["run_type"], "automatic")
        send.assert_called_once()

    def test_automatic_retry_before_schedule_time_does_not_consume_daily_run(self):
        existing = {
            "id": 42,
            "status": "retrying",
            "renewal_cycle_id": "cycle-1",
            "retry_count": 1,
            "attempt_records": [{
                "reminder_log_id": 42,
                "attempt_number": 1,
                "status": "failed",
                "attempted_at": datetime(2026, 12, 1, 8, 54),
                "error_message": "Slack API request timed out.",
            }],
        }
        candidate = retry_reminder(
            existing=existing,
            attempted_at=datetime(2026, 12, 1, 8, 54),
        )
        retry_run, retry_cursor, _send = self.run_scheduler(
            existing=existing,
            retry_candidates=[candidate],
            run_type="automatic",
            include_new_due=False,
            now=datetime(
                2026,
                12,
                1,
                8,
                59,
                tzinfo=ZoneInfo("America/New_York"),
            ),
        )
        self.assertEqual(retry_run["successfulNotifications"], 1)
        self.assertEqual(retry_cursor.run_records[0]["reminders_found"], 0)

        scheduled_run, _scheduled_cursor, scheduled_send = self.run_scheduler(
            run_type="automatic",
            completed_today=0,
            expiry_date=datetime(2026, 12, 1, 9, 0, 1),
        )
        self.assertEqual(scheduled_run["successfulNotifications"], 1)
        scheduled_send.assert_called_once()

    def test_automatic_scheduler_respects_stop_all_messages(self):
        result, cursor, send = self.run_scheduler(
            run_type="automatic",
            stop_all=True,
        )
        self.assertIsNone(result)
        self.assertEqual(cursor.run_records, [])
        send.assert_not_called()

    def test_only_slack_delivery_is_attempted_even_if_email_and_sms_are_enabled(self):
        _result, _cursor, send = self.run_scheduler()
        send.assert_called_once()
        recipient = send.call_args.args[0]
        self.assertEqual(recipient["status"], "active")
        self.assertTrue(recipient["slack_enabled"])
        self.assertEqual(recipient["slack_channel"], "C123")

    def test_fourth_failure_is_terminal(self):
        existing = {
            "id": 42,
            "status": "retrying",
            "renewal_cycle_id": "cycle-1",
            "retry_count": 3,
            "attempt_records": [
                {
                    "reminder_log_id": 42,
                    "attempt_number": attempt_number,
                    "status": "failed",
                    "attempted_at": datetime(2026, 12, 1, 8, 54),
                }
                for attempt_number in (1, 2)
            ],
        }
        candidate = retry_reminder(
            existing=existing,
            attempted_at=datetime(2026, 12, 1, 8, 54),
        )
        candidate["next_retry_at"] = datetime(2026, 12, 1, 8, 59)
        result, cursor, send = self.run_scheduler(
            existing=existing,
            retry_candidates=[candidate],
            now=datetime(
                2026,
                12,
                1,
                9,
                0,
                tzinfo=ZoneInfo("America/New_York"),
            ),
            send_result={
                "success": False,
                "error": {
                    "code": "timeout",
                    "detail": "Slack API request timed out.",
                },
                "provider_message_id": None,
                "channel": "C123",
            },
        )

        self.assertEqual(result["failedNotifications"], 1)
        self.assertEqual(result["retryScheduled"], 0)
        self.assertEqual(existing["status"], "failed")
        self.assertEqual(existing["retry_count"], 4)
        send.assert_called_once()

    def test_retry_delay_is_five_minutes(self):
        self.assertEqual(
            scheduler_model.SLACK_RETRY_DELAY,
            timedelta(minutes=5),
        )


if __name__ == "__main__":
    unittest.main()
