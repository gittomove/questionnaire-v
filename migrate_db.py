#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Скрипт для миграции базы данных
Добавляет колонку 'daily_routine_medications' в таблицу responses
"""

import sqlite3
import os
from datetime import datetime

DATABASE = 'questionnaire.db'

def backup_database():
    """Создаем бэкап базы на всякий случай"""
    if os.path.exists(DATABASE):
        backup_name = f"questionnaire.db.backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        import shutil
        shutil.copy2(DATABASE, backup_name)
        print(f"✓ Создан бэкап: {backup_name}")
        return backup_name
    return None

def migrate():
    """Добавляем колонку daily_routine_medications"""
    if not os.path.exists(DATABASE):
        print(f"✗ База не найдена: {DATABASE}")
        print("  База создастся автоматически при первом запуске приложения")
        return

    backup_file = backup_database()

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    try:
        cursor.execute("PRAGMA table_info(responses)")
        columns = [column[1] for column in cursor.fetchall()]

        if 'daily_routine_medications' not in columns:
            print("Добавляем новую колонку в таблицу...")
            cursor.execute("ALTER TABLE responses ADD COLUMN daily_routine_medications TEXT")
            conn.commit()
            print("✓ Миграция прошла успешно!")
            print("  Колонка 'daily_routine_medications' добавлена")
        else:
            print("✓ Колонка уже существует")
            print("  Миграция не требуется")

        cursor.execute("PRAGMA table_info(responses)")
        columns = cursor.fetchall()
        print("\nТекущая структура таблицы:")
        print("-" * 50)
        for col in columns:
            print(f"  {col[1]} ({col[2]})")
        print("-" * 50)

    except Exception as e:
        print(f"✗ Ошибка миграции: {e}")
        conn.rollback()
        if backup_file:
            print(f"\n  Можно восстановить из бэкапа: {backup_file}")
        raise

    finally:
        conn.close()

def main():
    print("=" * 50)
    print("Миграция базы данных")
    print("=" * 50)
    print()

    try:
        migrate()
        print()
        print("✓ Всё готово!")
        print()
        print("Можно запускать приложение:")
        print("  python app.py")
    except Exception as e:
        print()
        print("✗ Миграция провалилась!")
        print(f"  Ошибка: {e}")
        exit(1)

if __name__ == "__main__":
    main()
