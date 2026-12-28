"""Проверка чтения доступности при отгрузке. Работает на временной базе."""
import os
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

import django


def check():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    django.setup()
    from desk.inventory import available_products

    rows = available_products().filter(pk=1).values_list("stock", "held", "free")
    sql, params = rows.query.sql_with_params()
    sql = sql.replace("%s", "?")
    with TemporaryDirectory() as folder:
        path = Path(folder) / "inventory.sqlite3"
        reader = sqlite3.connect(path, isolation_level=None)
        writer = sqlite3.connect(path, isolation_level=None)
        try:
            reader.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE desk_product (
                    id INTEGER PRIMARY KEY, name TEXT, unit TEXT, price INTEGER,
                    stock INTEGER, revision INTEGER
                );
                CREATE TABLE desk_order (id INTEGER PRIMARY KEY, state TEXT);
                CREATE TABLE desk_item (
                    id INTEGER PRIMARY KEY, product_id INTEGER, order_id INTEGER, qty INTEGER
                );
                INSERT INTO desk_product VALUES (1, 'Бумага А4', 'уп.', 10000, 10, 1);
                INSERT INTO desk_product VALUES (2, 'Папка', 'шт.', 4050, 4, 1);
                INSERT INTO desk_order VALUES (1, 'queued'), (2, 'review');
                INSERT INTO desk_item VALUES (1, 1, 1, 7), (2, 1, 2, 5);
            """)
            def read():
                return reader.execute(sql, params).fetchone()

            # Товар без заказов должен остаться в каталоге с нулевым резервом.
            all_rows = available_products().order_by("pk").values_list("pk", "stock", "held", "free")
            all_sql, all_params = all_rows.query.sql_with_params()
            catalog = reader.execute(all_sql.replace("%s", "?"), all_params).fetchall()
            assert catalog == [(1, 10, 7, 3), (2, 4, 0, 4)], catalog

            before = read()
            writer.execute("BEGIN IMMEDIATE")
            writer.execute("UPDATE desk_product SET stock = stock - 7, revision = revision + 1 WHERE id = 1")
            during = read()
            writer.execute("UPDATE desk_order SET state = 'shipped' WHERE id = 1")

            def commit_shipment(stock):
                writer.commit()
                return stock

            reader.create_function("commit_shipment", 1, commit_shipment)
            crossing = reader.execute(
                f"SELECT commit_shipment(stock), held, free FROM ({sql})", params
            ).fetchone()
            after = read()
            assert before == during == crossing == (10, 7, 3), (before, during, crossing)
            assert after == (3, 0, 3), after
            print("Физический запас, резерв, свободно")
            for label, result in zip(("До выдачи", "Во время списания", "При фиксации", "После выдачи"),
                                     (before, during, crossing, after)):
                print(label, *result)
        finally:
            reader.close()
            writer.close()


if __name__ == "__main__":
    check()
