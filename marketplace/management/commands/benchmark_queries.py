"""
Команда для демонстрації оптимізації SQL-запитів та індексування (Етап 4).
Показує EXPLAIN QUERY PLAN та час виконання фільтрації по status + category_id.
"""
import time

from django.core.management.base import BaseCommand
from django.db import connection

from marketplace.models import Category


class Command(BaseCommand):
    help = "Аналізує план виконання SQL-запиту списку оголошень (EXPLAIN QUERY PLAN)."

    def handle(self, *args, **options):
        cat = Category.objects.first()
        category_id = cat.id if cat else 1

        sql = """
            SELECT id, title, price, created_at
            FROM mp_listings
            WHERE status = %s AND category_id = %s
            ORDER BY created_at DESC
            LIMIT 20
        """
        params = ["active", category_id]

        with connection.cursor() as cursor:
            explain_prefix = "EXPLAIN QUERY PLAN" if connection.vendor == "sqlite" else "EXPLAIN ANALYZE"
            cursor.execute(f"{explain_prefix} {sql}", params)
            plan_rows = cursor.fetchall()

            start = time.perf_counter()
            cursor.execute(sql, params)
            cursor.fetchall()
            elapsed_ms = (time.perf_counter() - start) * 1000

        self.stdout.write(self.style.MIGRATE_HEADING("План виконання запиту:"))
        for row in plan_rows:
            self.stdout.write(f"  {row}")
        self.stdout.write(self.style.SUCCESS(f"Час виконання: {elapsed_ms:.3f} мс"))
