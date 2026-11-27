"""Учебный журнал работы с клиентами."""

import argparse
from contextlib import closing
from datetime import date
import sqlite3


STAGES = (
    "Первый контакт",
    "Переговоры",
    "Согласование договора",
    "Договор подписан",
)
CHANNELS = {"call": "Звонок", "email": "Письмо", "meeting": "Встреча"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS clients (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    contact TEXT NOT NULL,
    stage INTEGER NOT NULL DEFAULT 0 CHECK (stage BETWEEN 0 AND 3)
);
CREATE TABLE IF NOT EXISTS interactions (
    id INTEGER PRIMARY KEY,
    client_id INTEGER NOT NULL REFERENCES clients(id),
    channel TEXT NOT NULL,
    occurred_on TEXT NOT NULL,
    note TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS contracts (
    client_id INTEGER PRIMARY KEY REFERENCES clients(id),
    number TEXT NOT NULL UNIQUE,
    signed_on TEXT NOT NULL
);
"""


class WorkflowError(Exception):
    """Действие нарушает порядок работы с клиентом."""


def add_client(db, args):
    cursor = db.execute(
        "INSERT INTO clients (name, contact) VALUES (?, ?)",
        (args.name, args.contact),
    )
    return f"Клиент №{cursor.lastrowid} добавлен. Этап: {STAGES[0]}."


def list_clients(db, _args):
    clients = db.execute(
        "SELECT id, name, contact, stage FROM clients ORDER BY id"
    ).fetchall()
    if not clients:
        return "Клиентов пока нет."
    return "\n".join(format_client(client) for client in clients)


def find_client(db, client_id):
    client = db.execute(
        "SELECT id, name, contact, stage FROM clients WHERE id = ?", (client_id,)
    ).fetchone()
    if client is None:
        raise WorkflowError(f"Клиент №{client_id} не найден.")
    return client


def format_client(client):
    return f"№{client['id']} | {client['name']} | {client['contact']} | {STAGES[client['stage']]}"


def show_client(db, args):
    client = find_client(db, args.client_id)
    lines = [format_client(client)]
    entries = db.execute(
        """SELECT channel, occurred_on, note FROM interactions
           WHERE client_id = ? ORDER BY occurred_on, id""",
        (client["id"],),
    ).fetchall()
    if entries:
        lines.append("История взаимодействий:")
        for entry in entries:
            lines.append(f"{entry['occurred_on']} | {CHANNELS[entry['channel']]} | {entry['note']}")
    else:
        lines.append("Взаимодействий пока нет.")
    contract = db.execute(
        "SELECT number, signed_on FROM contracts WHERE client_id = ?", (client["id"],)
    ).fetchone()
    if contract:
        lines.append(f"Договор №{contract['number']} подписан {contract['signed_on']}.")
    return "\n".join(lines)


def log_interaction(db, args):
    client = find_client(db, args.client_id)
    db.execute(
        "INSERT INTO interactions (client_id, channel, occurred_on, note) VALUES (?, ?, ?, ?)",
        (client["id"], args.channel, args.date, args.note),
    )
    return f"Запись «{CHANNELS[args.channel]}» добавлена в историю клиента №{client['id']}."


def advance_stage(db, args):
    client = find_client(db, args.client_id)
    stage = client["stage"]
    if stage == 3:
        raise WorkflowError("Договор уже подписан.")
    if stage == 2:
        raise WorkflowError("Для завершения согласования запишите подписанный договор командой sign.")
    if stage == 0 and not db.execute(
        "SELECT 1 FROM interactions WHERE client_id = ? LIMIT 1", (client["id"],)
    ).fetchone():
        raise WorkflowError("Сначала запишите первое взаимодействие командой log.")
    db.execute("UPDATE clients SET stage = ? WHERE id = ?", (stage + 1, client["id"]))
    return f"Клиент №{client['id']} переведён на этап «{STAGES[stage + 1]}»."


def sign_contract(db, args):
    client = find_client(db, args.client_id)
    if client["stage"] == 3:
        raise WorkflowError("Договор уже подписан.")
    if client["stage"] != 2:
        raise WorkflowError("Подписание доступно после перехода на этап «Согласование договора».")
    if db.execute("SELECT 1 FROM contracts WHERE number = ?", (args.number,)).fetchone():
        raise WorkflowError(f"Номер договора {args.number} уже используется.")
    db.execute(
        "INSERT INTO contracts (client_id, number, signed_on) VALUES (?, ?, ?)",
        (client["id"], args.number, args.date),
    )
    db.execute("UPDATE clients SET stage = 3 WHERE id = ?", (client["id"],))
    return f"Для клиента №{client['id']} записан договор №{args.number} от {args.date}."


def nonempty(value):
    value = value.strip()
    if not value:
        raise argparse.ArgumentTypeError("значение не должно быть пустым")
    return value


def positive_id(value):
    try:
        client_id = int(value)
        if 0 < client_id <= 2**63 - 1:
            return client_id
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("укажите положительный номер клиента")


def valid_date(value):
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() == value:
            return value
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("укажите существующую дату в формате ГГГГ-ММ-ДД")


def build_parser():
    parser = argparse.ArgumentParser(description="Учёт взаимодействий с клиентами и подписанных договоров")
    parser.add_argument("--db", default="crm.sqlite3", help="путь к базе (по умолчанию crm.sqlite3)")
    commands = parser.add_subparsers(dest="command", title="команды", required=True)

    add = commands.add_parser("add", help="завести карточку клиента")
    add.add_argument("name", type=nonempty, help="имя клиента или название компании")
    add.add_argument("contact", type=nonempty, help="телефон или электронная почта")
    add.set_defaults(action=add_client, writes=True)

    listing = commands.add_parser("list", help="показать всех клиентов и их этапы")
    listing.set_defaults(action=list_clients, writes=False)

    show = commands.add_parser("show", help="показать карточку клиента и историю")
    show.add_argument("client_id", type=positive_id, help="номер клиента")
    show.set_defaults(action=show_client, writes=False)

    log = commands.add_parser("log", help="записать взаимодействие с клиентом")
    log.add_argument("client_id", type=positive_id, help="номер клиента")
    log.add_argument("channel", choices=CHANNELS, help="звонок (call), письмо (email) или встреча (meeting)")
    log.add_argument("note", type=nonempty, help="краткий итог общения")
    log.add_argument("--date", type=valid_date, default=date.today().isoformat(), help="дата ГГГГ-ММ-ДД")
    log.set_defaults(action=log_interaction, writes=True)

    advance = commands.add_parser("advance", help="перевести клиента на следующий этап")
    advance.add_argument("client_id", type=positive_id, help="номер клиента")
    advance.set_defaults(action=advance_stage, writes=True)

    sign = commands.add_parser("sign", help="записать подписанный договор")
    sign.add_argument("client_id", type=positive_id, help="номер клиента")
    sign.add_argument("number", type=nonempty, help="уникальный номер договора")
    sign.add_argument("date", type=valid_date, help="дата подписания ГГГГ-ММ-ДД")
    sign.set_defaults(action=sign_contract, writes=True)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        with closing(sqlite3.connect(args.db)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            db.executescript(SCHEMA)
            with db:
                db.execute("BEGIN IMMEDIATE" if args.writes else "BEGIN")
                result = args.action(db, args)
    except WorkflowError as error:
        print(f"Ошибка: {error}")
        return 1
    except sqlite3.Error as error:
        print(f"Ошибка базы SQLite: {error}")
        return 1
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
