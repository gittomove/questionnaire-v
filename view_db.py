import sqlite3
from datetime import datetime

DATABASE = 'questionnaire.db'

def view_all_responses():
    """Показываем все сохраненные анкеты из базы"""
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute('''
        SELECT id, submission_time, weight, heart_rate, edema, smoking_status,
               cigarette_count, ai_score, ai_feedback
        FROM responses
        ORDER BY submission_time DESC
    ''')

    results = cursor.fetchall()
    conn.close()

    if not results:
        print("В базе пока нет записей")
        return

    print("=" * 100)
    print(f"Всего записей: {len(results)}")
    print("=" * 100)

    for row in results:
        print(f"\nID: {row[0]}")
        print(f"Время заполнения: {row[1]}")
        print(f"Вес: {row[2]}")
        print(f"ЧСС: {row[3]}")
        print(f"Отеки: {row[4]}")
        print(f"Статус курения: {row[5]}")
        print(f"Сигарет в день: {row[6]}")
        print(f"Оценка риска: {row[7]}/100")
        print(f"Рекомендации AI: {row[8]}")
        print("-" * 100)

if __name__ == '__main__':
    view_all_responses()
