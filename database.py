from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


def ts(offset_seconds: int = 0) -> str:
    now = datetime.now(timezone.utc).replace(microsecond=0)
    return (now + timedelta(seconds=offset_seconds)).isoformat()


class Database:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def initialize(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)
            count = conn.execute("select count(*) as total from matched_messages").fetchone()["total"]
            if count == 0:
                self._seed(conn)
            conn.commit()

    def ping(self) -> None:
        with self.connect() as conn:
            conn.execute("select 1").fetchone()

    def _seed(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            insert into settings values
            (1,'Signal Desk Moscow',1,0,20,5,20,1842,'Ольга Маркова',?)
            """,
            (ts(),),
        )
        conn.execute(
            """
            insert into ai_context values
            (1,?,?,?,?,?,?)
            """,
            (
                "Платформа мониторит Telegram-обсуждения, оценивает релевантность и готовит черновики для ручного подтверждения.",
                "Спокойный, экспертный, уважительный.",
                "Сначала полезность, потом мягкое предложение. Никакого автосенда.",
                "Короткий практичный ответ с 1-2 полезными тезисами.",
                "Агрессивная продажа, уход в ЛС без запроса, массовый тон.",
                ts(),
            ),
        )
        conn.executemany(
            """
            insert into telegram_accounts
            (label,phone_number,status,rate_limit_status,flood_wait_until,last_active_at,last_error,outbound_per_hour_limit,outbound_per_day_limit,updated_at)
            values (?,?,?,?,?,?,?,?,?,?)
            """,
            [
                ("Core Sales RU", "+7 900 100-10-10", "active", "ready", None, ts(-300), None, 5, 20, ts()),
                ("Community Support", "+7 900 100-20-20", "restricted", "flood_wait", ts(3600), ts(-1800), "FLOOD_WAIT_3600", 4, 16, ts()),
                ("Founder Account", "+7 900 100-30-30", "reauthorization_required", "reauth_required", None, ts(-86000), "Session revoked", 2, 8, ts()),
            ],
        )
        conn.executemany(
            """
            insert into keyword_groups
            (name,description,keywords,exact_keywords,negative_keywords,morphology_enabled,updated_at)
            values (?,?,?,?,?,?,?)
            """,
            [
                ("CRM Intent", "CRM, воронки и лиды.", '["crm","воронка","лиды"]', '["ищу crm"]', '["вакансия"]', 1, ts()),
                ("Telegram Support", "Мониторинг Telegram-чатов и комментариев.", '["telegram","чат","комментарии"]', '["мониторинг telegram"]', '["розыгрыш"]', 1, ts()),
                ("AI Copilot", "AI-ассистенты с ручным подтверждением.", '["ai","copilot","gpt"]', '["ai copilot"]', '["midjourney"]', 1, ts()),
            ],
        )
        conn.executemany(
            """
            insert into sources
            (url,title,type,status,keyword_group_ids,last_checked_at,notes,updated_at)
            values (?,?,?,?,?,?,?,?)
            """,
            [
                ("https://t.me/saas_rus", "@saas_rus", "chat", "active", "[1,2]", ts(-120), "Публичный чат по SaaS.", ts()),
                ("https://t.me/ai_founders", "@ai_founders", "channel", "active", "[2,3]", ts(-300), "Канал и комментарии.", ts()),
                ("https://t.me/community_marketing", "@community_marketing", "comments", "paused", "[2]", ts(-1400), "Пауза из-за шума.", ts()),
            ],
        )
        conn.executemany(
            """
            insert into matched_messages
            (source_id,tg_message_id,author_username,author_display_name,text,surrounding_context,permalink,timestamp,keyword_group_id,keyword_matched,status,updated_at)
            values (?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            [
                (1, 5001, "ivan_growth", "Ivan", "Кто посоветует CRM для маленькой команды без тяжелого внедрения?", "До этого жаловались на хаос в лидах.", "https://t.me/saas_rus/5001", ts(-1080), 1, "crm", "pending", ts()),
                (2, 6102, "alena_ops", "Alena", "Есть ли AI-ассистент для ответов без автоспама?", "Обсуждают контроль качества операторов.", "https://t.me/ai_founders/6102", ts(-2520), 3, "ai", "pending", ts()),
                (1, 5033, "dmitry_pm", "Dmitry", "Кто мониторит Telegram-чаты по интенту и не тонет в таблицах?", "Говорят про потери лидов между менеджерами.", "https://t.me/saas_rus/5033", ts(-600), 2, "telegram", "pending", ts()),
                (2, 6120, "nik_comment", "Nikita", "Как отслеживать комментарии в Telegram-канале по ключевым словам?", "Ищут единый inbox.", "https://t.me/ai_founders/6120", ts(-4200), 2, "telegram", "approved", ts()),
            ],
        )
        conn.executemany(
            """
            insert into ai_analyses
            (matched_message_id,relevance_score,risk_level,recommendation,reasoning,drafts,model_name,tokens_used)
            values (?,?,?,?,?,?,?,?)
            """,
            [
                (1, 9, "low", "reply_in_thread", "Явный запрос, контекст открытый, публичный ответ уместен.", json.dumps({"neutral": "Если нужен быстрый старт, я бы смотрел на CRM с простой воронкой. Могу написать короткий чек-лист выбора.", "expert": "Для маленькой команды обычно важны скорость запуска, видимость по лидам и история коммуникаций. Могу скинуть практичный чек-лист выбора CRM без перегруза.", "short": "Смотрите на CRM с быстрым стартом и понятной воронкой.", "consultative": "Я бы сначала уточнил количество источников лидов и этапы воронки."}, ensure_ascii=False), "gpt-4.1", 732),
                (2, 10, "low", "reply_in_thread", "Запрос почти полностью совпадает с продуктом. Главное не звучать как автоворонка.", json.dumps({"neutral": "Да, такой подход возможен: AI помогает с анализом и черновиком, а человек вручную подтверждает отправку.", "expert": "Рабочая схема обычно такая: мониторинг источников, AI-оценка релевантности и риска, затем несколько черновиков на выбор оператора.", "short": "Да, есть такие системы: AI предлагает черновик, а человек подтверждает каждую отправку.", "consultative": "Если для вас важен контроль качества, я бы смотрел только на human-in-the-loop сценарии."}, ensure_ascii=False), "gpt-4.1", 801),
                (3, 8, "medium", "reply_in_thread", "Проблема релевантна, но лучше отвечать полезной структурой процесса, а не сразу продавать.", json.dumps({"neutral": "Обычно помогает единая лента: источник, ключевое слово, оценка релевантности и action log.", "expert": "Я бы строил это как единый inbox с AI-сортировкой, оценкой риска и ручным выбором ответа.", "short": "Нужен единый inbox с фильтрами, а не набор ссылок и таблиц.", "consultative": "Если хотите, могу кратко набросать минимальную структуру такого inbox."}, ensure_ascii=False), "gpt-4.1", 697),
                (4, 8, "medium", "reply_in_thread", "Тема релевантна, но важно не выглядеть продавцом.", json.dumps({"neutral": "Обычно это собирают в единый inbox с фильтрами и ключевыми группами.", "expert": "Я бы строил это как мониторинг источников, групп ключей и рабочего inbox для операторов.", "short": "Лучше собирать это в единый inbox, а не в таблицах.", "consultative": "Могу описать, как разложить такой поток по очереди обработки."}, ensure_ascii=False), "gpt-4.1", 688),
            ],
        )
        conn.execute(
            """
            insert into dispatch_requests
            (matched_message_id,account_id,draft_variant,final_text,status,scheduled_for,sent_at,created_at)
            values (4,1,'expert','Я бы строил это как мониторинг источников, групп ключей и рабочего inbox для операторов.','sent',?,?,?)
            """,
            (ts(-3300), ts(-3240), ts(-3300)),
        )
        conn.executemany(
            """
            insert into action_logs
            (matched_message_id,operator_name,account_id,action_type,final_text,status,error_message,timestamp)
            values (?,?,?,?,?,?,?,?)
            """,
            [
                (4, "Ольга Маркова", 1, "send_succeeded", "Я бы строил это как мониторинг источников, групп ключей и рабочего inbox для операторов.", "sent", None, ts(-3240)),
                (None, "Система", 2, "account_paused", None, "failed", "FLOOD_WAIT_3600", ts(-7200)),
                (2, "Ольга Маркова", None, "reviewed", "Подготовлено к ручному ответу", "draft", None, ts(-1800)),
            ],
        )

    def get_bootstrap(self) -> dict[str, Any]:
        settings = self.get_settings()
        accounts = self.list_accounts()
        sources = self.list_sources()
        inbox = self.list_inbox()
        logs = self.list_logs()
        return {
            "dashboard": self.get_dashboard(settings, accounts, sources, inbox, logs),
            "accounts": accounts,
            "sources": sources,
            "keywordGroups": self.list_keyword_groups(),
            "aiContext": self.get_ai_context(),
            "settings": settings,
            "inbox": inbox,
            "logs": logs,
        }

    def get_dashboard(self, settings: dict[str, Any], accounts: list[dict[str, Any]], sources: list[dict[str, Any]], inbox: list[dict[str, Any]], logs: list[dict[str, Any]]) -> dict[str, Any]:
        pending = [item for item in inbox if item["status"] == "pending"]
        sent = [item for item in logs if item["actionType"] == "send_succeeded"]
        return {
            "workspaceName": settings["workspaceName"],
            "monitorOnly": settings["monitorOnly"],
            "metrics": [
                {"label": "Просканировано", "value": settings["messagesScannedTotal"], "hint": "Всего прошло через мониторинг"},
                {"label": "Совпадений", "value": len(inbox), "hint": "Сработали ключевые группы"},
                {"label": "Ожидают review", "value": len(pending), "hint": "Требуют решения оператора"},
                {"label": "Отправлено", "value": len(sent), "hint": "Успешные отправки или симуляции"},
                {"label": "Активные аккаунты", "value": len([a for a in accounts if a["status"] == "active"]), "hint": "Готовы к работе"},
            ],
            "pipeline": {
                "detected": len(inbox),
                "analyzed": len([item for item in inbox if item["analysis"]]),
                "pendingReview": len(pending),
                "approved": len([item for item in inbox if item["status"] == "approved"]),
                "sent": len(sent),
            },
            "alerts": [
                {"title": "Аккаунты требуют внимания", "value": len([a for a in accounts if a["status"] != "active" or a["rateLimitStatus"] != "ready"]), "tone": "warn", "detail": "Flood wait, пауза или переавторизация."},
                {"title": "Источники на паузе", "value": len([s for s in sources if s["status"] == "paused"]), "tone": "neutral", "detail": "Можно вернуть в активный мониторинг позже."},
                {"title": "Средний/высокий риск", "value": len([i for i in pending if i["analysis"]["riskLevel"] != "low"]), "tone": "danger", "detail": "Требуют особенно аккуратного review."},
            ],
            "recentMatches": pending[:3],
        }

    def list_accounts(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                select id,label,phone_number,status,rate_limit_status,flood_wait_until,last_active_at,last_error,outbound_per_hour_limit,outbound_per_day_limit
                from telegram_accounts
                order by case status when 'active' then 0 when 'restricted' then 1 else 2 end, label collate nocase
                """
            ).fetchall()
        return [
            {
                "id": row["id"],
                "label": row["label"],
                "phoneNumber": row["phone_number"],
                "status": row["status"],
                "rateLimitStatus": row["rate_limit_status"],
                "floodWaitUntil": row["flood_wait_until"],
                "lastActiveAt": row["last_active_at"],
                "lastError": row["last_error"],
                "hourlyLimit": row["outbound_per_hour_limit"],
                "dailyLimit": row["outbound_per_day_limit"],
            }
            for row in rows
        ]

    def create_account(self, label: str, phone_number: str) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                insert into telegram_accounts
                (label,phone_number,status,rate_limit_status,flood_wait_until,last_active_at,last_error,outbound_per_hour_limit,outbound_per_day_limit,updated_at)
                values (?,?,'reauthorization_required','reauth_required',null,null,'OTP/2FA flow будет добавлен на этапе MTProto worker',5,20,?)
                """,
                (label.strip(), phone_number.strip(), ts()),
            )
            conn.commit()

    def list_sources(self) -> list[dict[str, Any]]:
        groups = {item["id"]: item["name"] for item in self.list_keyword_groups()}
        with self.connect() as conn:
            rows = conn.execute(
                """
                select id,url,title,type,status,keyword_group_ids,last_checked_at,notes
                from sources
                order by case status when 'active' then 0 when 'paused' then 1 else 2 end, title collate nocase
                """
            ).fetchall()
        result = []
        for row in rows:
            ids = json.loads(row["keyword_group_ids"] or "[]")
            result.append(
                {
                    "id": row["id"],
                    "url": row["url"],
                    "title": row["title"],
                    "type": row["type"],
                    "status": row["status"],
                    "keywordGroupIds": ids,
                    "keywordGroups": [groups[group_id] for group_id in ids if group_id in groups],
                    "lastCheckedAt": row["last_checked_at"],
                    "notes": row["notes"],
                }
            )
        return result

    def create_source(self, title: str, url: str, source_type: str, keyword_group_ids: list[int], notes: str) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                insert into sources
                (url,title,type,status,keyword_group_ids,last_checked_at,notes,updated_at)
                values (?,?,?,'active',?,?,?,?)
                """,
                (url.strip(), title.strip(), source_type, json.dumps(keyword_group_ids), ts(), notes.strip(), ts()),
            )
            conn.commit()

    def list_keyword_groups(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                select id,name,description,keywords,exact_keywords,negative_keywords,morphology_enabled
                from keyword_groups
                order by name collate nocase
                """
            ).fetchall()
        return [
            {
                "id": row["id"],
                "name": row["name"],
                "description": row["description"],
                "keywords": json.loads(row["keywords"] or "[]"),
                "exactKeywords": json.loads(row["exact_keywords"] or "[]"),
                "negativeKeywords": json.loads(row["negative_keywords"] or "[]"),
                "morphologyEnabled": bool(row["morphology_enabled"]),
            }
            for row in rows
        ]

    def create_keyword_group(self, name: str, description: str, keywords: list[str], exact_keywords: list[str], negative_keywords: list[str], morphology_enabled: bool) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                insert into keyword_groups
                (name,description,keywords,exact_keywords,negative_keywords,morphology_enabled,updated_at)
                values (?,?,?,?,?,?,?)
                """,
                (
                    name.strip(),
                    description.strip(),
                    json.dumps(keywords, ensure_ascii=False),
                    json.dumps(exact_keywords, ensure_ascii=False),
                    json.dumps(negative_keywords, ensure_ascii=False),
                    1 if morphology_enabled else 0,
                    ts(),
                ),
            )
            conn.commit()

    def get_ai_context(self) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("select * from ai_context where id = 1").fetchone()
        return {
            "productDescription": row["product_description"],
            "toneOfVoice": row["tone_of_voice"],
            "rules": row["rules"],
            "goodExamples": row["good_examples"],
            "badExamples": row["bad_examples"],
            "updatedAt": row["updated_at"],
        }

    def update_ai_context(self, payload: dict[str, str]) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                update ai_context
                set product_description=?, tone_of_voice=?, rules=?, good_examples=?, bad_examples=?, updated_at=?
                where id = 1
                """,
                (
                    payload["productDescription"].strip(),
                    payload["toneOfVoice"].strip(),
                    payload["rules"].strip(),
                    payload["goodExamples"].strip(),
                    payload["badExamples"].strip(),
                    ts(),
                ),
            )
            conn.commit()

    def get_settings(self) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("select * from settings where id = 1").fetchone()
        return {
            "workspaceName": row["workspace_name"],
            "monitorOnly": bool(row["monitor_only"]),
            "allowDirectMessages": bool(row["allow_direct_messages"]),
            "minDispatchDelaySeconds": row["min_dispatch_delay_seconds"],
            "maxMessagesPerHour": row["max_messages_per_hour"],
            "maxMessagesPerDay": row["max_messages_per_day"],
            "messagesScannedTotal": row["messages_scanned_total"],
            "currentOperatorName": row["current_operator_name"],
            "updatedAt": row["updated_at"],
        }

    def update_settings(self, payload: dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                update settings
                set workspace_name=?, monitor_only=?, allow_direct_messages=?, min_dispatch_delay_seconds=?, max_messages_per_hour=?, max_messages_per_day=?, updated_at=?
                where id = 1
                """,
                (
                    payload["workspaceName"].strip(),
                    1 if payload["monitorOnly"] else 0,
                    1 if payload["allowDirectMessages"] else 0,
                    int(payload["minDispatchDelaySeconds"]),
                    int(payload["maxMessagesPerHour"]),
                    int(payload["maxMessagesPerDay"]),
                    ts(),
                ),
            )
            conn.commit()

    def list_inbox(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                select
                    m.id, m.source_id, m.tg_message_id, m.author_username, m.author_display_name,
                    m.text, m.surrounding_context, m.permalink, m.timestamp, m.keyword_matched, m.status,
                    s.title as source_title,
                    a.relevance_score, a.risk_level, a.recommendation, a.reasoning, a.drafts, a.model_name, a.tokens_used
                from matched_messages m
                left join sources s on s.id = m.source_id
                left join ai_analyses a on a.matched_message_id = m.id
                order by datetime(m.timestamp) desc
                """
            ).fetchall()
        return [
            {
                "id": row["id"],
                "sourceId": row["source_id"],
                "sourceTitle": row["source_title"],
                "tgMessageId": row["tg_message_id"],
                "authorUsername": row["author_username"],
                "authorDisplayName": row["author_display_name"],
                "text": row["text"],
                "surroundingContext": row["surrounding_context"],
                "permalink": row["permalink"],
                "timestamp": row["timestamp"],
                "keywordMatched": row["keyword_matched"],
                "status": row["status"],
                "analysis": {
                    "relevanceScore": row["relevance_score"],
                    "riskLevel": row["risk_level"],
                    "recommendation": row["recommendation"],
                    "reasoning": row["reasoning"],
                    "drafts": json.loads(row["drafts"] or "{}"),
                    "modelName": row["model_name"],
                    "tokensUsed": row["tokens_used"],
                },
            }
            for row in rows
        ]

    def list_logs(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                select l.id, l.matched_message_id, l.operator_name, l.action_type, l.final_text, l.status, l.error_message, l.timestamp,
                       a.label as account_label, m.text as message_text, s.title as source_title
                from action_logs l
                left join telegram_accounts a on a.id = l.account_id
                left join matched_messages m on m.id = l.matched_message_id
                left join sources s on s.id = m.source_id
                order by datetime(l.timestamp) desc
                """
            ).fetchall()
        return [
            {
                "id": row["id"],
                "matchedMessageId": row["matched_message_id"],
                "operatorName": row["operator_name"],
                "actionType": row["action_type"],
                "finalText": row["final_text"],
                "status": row["status"],
                "errorMessage": row["error_message"],
                "timestamp": row["timestamp"],
                "accountLabel": row["account_label"],
                "messageText": row["message_text"],
                "sourceTitle": row["source_title"],
            }
            for row in rows
        ]

    def approve_message(self, message_id: int, account_id: int, draft_variant: str, final_text: str) -> None:
        if not final_text.strip():
            raise ValueError("Финальный текст ответа не должен быть пустым.")
        settings = self.get_settings()
        if settings["monitorOnly"]:
            raise ValueError("Сейчас включен режим 'Только мониторинг'.")
        with self.connect() as conn:
            message = conn.execute("select status from matched_messages where id = ?", (message_id,)).fetchone()
            if message is None:
                raise ValueError("Сообщение не найдено.")
            if message["status"] != "pending":
                raise ValueError("Подтвердить можно только сообщение со статусом pending.")
            account = conn.execute(
                "select status, rate_limit_status from telegram_accounts where id = ?",
                (account_id,),
            ).fetchone()
            if account is None or account["status"] != "active" or account["rate_limit_status"] != "ready":
                raise ValueError("Выбранный аккаунт сейчас недоступен для отправки.")
            conn.execute("update matched_messages set status = 'approved', updated_at = ? where id = ?", (ts(), message_id))
            conn.execute(
                """
                insert into dispatch_requests
                (matched_message_id,account_id,draft_variant,final_text,status,scheduled_for,sent_at,created_at)
                values (?,?,?,?,?,?,null,?)
                """,
                (
                    message_id,
                    account_id,
                    draft_variant,
                    final_text.strip(),
                    "queued",
                    ts(settings["minDispatchDelaySeconds"]),
                    ts(),
                ),
            )
            conn.execute(
                """
                insert into action_logs
                (matched_message_id,operator_name,account_id,action_type,final_text,status,error_message,timestamp)
                values (?,?,?,?,?,?,null,?)
                """,
                (message_id, settings["currentOperatorName"], account_id, "approved", final_text.strip(), "queued", ts()),
            )
            conn.commit()

    def reject_message(self, message_id: int, reason: str | None = None) -> None:
        self._close_message(message_id, "rejected", "rejected", reason or "Оператор отклонил рекомендацию.")

    def mark_irrelevant(self, message_id: int, note: str | None = None) -> None:
        self._close_message(message_id, "irrelevant", "marked_irrelevant", note or "Сообщение помечено как нецелевое.")

    def _close_message(self, message_id: int, status: str, action_type: str, text: str) -> None:
        settings = self.get_settings()
        with self.connect() as conn:
            message = conn.execute("select status from matched_messages where id = ?", (message_id,)).fetchone()
            if message is None:
                raise ValueError("Сообщение не найдено.")
            if message["status"] != "pending":
                raise ValueError("Изменить можно только сообщение со статусом pending.")
            conn.execute("update matched_messages set status = ?, updated_at = ? where id = ?", (status, ts(), message_id))
            conn.execute(
                """
                insert into action_logs
                (matched_message_id,operator_name,account_id,action_type,final_text,status,error_message,timestamp)
                values (?,?,null,?,?,null,null,?)
                """,
                (message_id, settings["currentOperatorName"], action_type, text, ts()),
            )
            conn.commit()


SCHEMA_SQL = """
create table if not exists settings (
    id integer primary key,
    workspace_name text not null,
    monitor_only integer not null default 1,
    allow_direct_messages integer not null default 0,
    min_dispatch_delay_seconds integer not null default 20,
    max_messages_per_hour integer not null default 5,
    max_messages_per_day integer not null default 20,
    messages_scanned_total integer not null default 0,
    current_operator_name text not null,
    updated_at text not null
);

create table if not exists ai_context (
    id integer primary key,
    product_description text not null,
    tone_of_voice text not null,
    rules text not null,
    good_examples text not null,
    bad_examples text not null,
    updated_at text not null
);

create table if not exists telegram_accounts (
    id integer primary key autoincrement,
    label text not null,
    phone_number text not null,
    status text not null,
    rate_limit_status text not null,
    flood_wait_until text,
    last_active_at text,
    last_error text,
    outbound_per_hour_limit integer not null,
    outbound_per_day_limit integer not null,
    updated_at text not null
);

create table if not exists keyword_groups (
    id integer primary key autoincrement,
    name text not null unique,
    description text not null,
    keywords text not null,
    exact_keywords text not null,
    negative_keywords text not null,
    morphology_enabled integer not null default 1,
    updated_at text not null
);

create table if not exists sources (
    id integer primary key autoincrement,
    url text not null unique,
    title text not null,
    type text not null,
    status text not null,
    keyword_group_ids text not null default '[]',
    last_checked_at text,
    notes text,
    updated_at text not null
);

create table if not exists matched_messages (
    id integer primary key autoincrement,
    source_id integer not null references sources(id) on delete cascade,
    tg_message_id integer not null,
    author_username text,
    author_display_name text,
    text text not null,
    surrounding_context text,
    permalink text,
    timestamp text not null,
    keyword_group_id integer references keyword_groups(id) on delete set null,
    keyword_matched text not null,
    status text not null,
    updated_at text not null
);

create table if not exists ai_analyses (
    id integer primary key autoincrement,
    matched_message_id integer not null unique references matched_messages(id) on delete cascade,
    relevance_score integer not null,
    risk_level text not null,
    recommendation text not null,
    reasoning text not null,
    drafts text not null,
    model_name text not null,
    tokens_used integer
);

create table if not exists dispatch_requests (
    id integer primary key autoincrement,
    matched_message_id integer not null references matched_messages(id) on delete cascade,
    account_id integer not null references telegram_accounts(id) on delete cascade,
    draft_variant text not null,
    final_text text not null,
    status text not null,
    scheduled_for text not null,
    sent_at text,
    created_at text not null
);

create table if not exists action_logs (
    id integer primary key autoincrement,
    matched_message_id integer references matched_messages(id) on delete set null,
    operator_name text not null,
    account_id integer references telegram_accounts(id) on delete set null,
    action_type text not null,
    final_text text,
    status text,
    error_message text,
    timestamp text not null
);
"""
