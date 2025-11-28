from flask import Flask, render_template, request, jsonify
import os
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from websockets.sync.client import connect
from openai import OpenAI
from medicaments_vocabulary import get_compact_speech_context, get_all_medicaments
from dotenv import load_dotenv

# Чиним кодировку в Windows, чтобы русский/казахский текст не превращался в кракозябры
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

load_dotenv()

def safe_print(*args, **kwargs):
    """Безопасный вывод текста на русском/казахском без ошибок кодировки"""
    try:
        print(*args, **kwargs)
    except UnicodeEncodeError:
        try:
            message = ' '.join(str(arg) for arg in args)
            print(message.encode('utf-8', errors='replace').decode('utf-8', errors='replace'))
        except Exception:
            print("[Текст содержит символы, которые не получается отобразить]")

app = Flask(__name__, template_folder='.')

UPLOAD_FOLDER = 'uploads'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

SONIOX_API_KEY = os.environ.get("SONIOX_API_KEY")
SONIOX_WEBSOCKET_URL = "wss://stt-rt.soniox.com/transcribe-websocket"

if not SONIOX_API_KEY:
    print("ВНИМАНИЕ: Не задан SONIOX_API_KEY!")
    print("Укажите его через: export SONIOX_API_KEY=<ваш_ключ>")

OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
if not OPENAI_API_KEY:
    print("ВНИМАНИЕ: Не задан OPENAI_API_KEY!")
    print("Укажите его через: export OPENAI_API_KEY=<ваш_ключ>")

openai_client = OpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY else None

DATABASE = 'questionnaire.db'

def init_db():
    """Подготавливаем базу данных при старте приложения"""
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS responses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            submission_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            weight TEXT,
            heart_rate TEXT,
            edema TEXT,
            smoking_status TEXT,
            cigarette_count TEXT,
            daily_routine TEXT,
            medications TEXT,
            ai_score INTEGER,
            ai_feedback TEXT
        )
    ''')

    # Мигрируем старую схему если нужно
    cursor.execute("PRAGMA table_info(responses)")
    columns = [col[1] for col in cursor.fetchall()]

    if 'daily_routine_medications' in columns and 'daily_routine' not in columns:
        print("Обновляем структуру базы...")
        try:
            cursor.execute('ALTER TABLE responses ADD COLUMN daily_routine TEXT')
            cursor.execute('ALTER TABLE responses ADD COLUMN medications TEXT')
            print("Колонки добавлены")
        except sqlite3.OperationalError:
            pass

    conn.commit()
    conn.close()
    print("База данных готова к работе")

init_db()

def transcribe_with_soniox(audio_path: str, language: str = "ru") -> str:
    """Преобразуем аудио в текст через Soniox API с распознаванием названий лекарств"""
    if not SONIOX_API_KEY:
        raise RuntimeError("Не задан SONIOX_API_KEY в переменных окружения")

    # Подключаем словарь медицинских терминов для лучшего распознавания
    speech_context = get_compact_speech_context(boost_medicaments=20, boost_medical_terms=15)

    config = {
        "api_key": SONIOX_API_KEY,
        "model": "stt-rt-v3",
        "audio_format": "auto",
        "speech_context": speech_context,
    }

    if language and language != "multi":
        config["language"] = language

    print("Подключаемся к Soniox...")
    with connect(SONIOX_WEBSOCKET_URL) as ws:
        ws.send(json.dumps(config))

        print("Отправляем аудио на распознавание...")
        with open(audio_path, "rb") as fh:
            while True:
                data = fh.read(3840)
                if len(data) == 0:
                    break
                ws.send(data)

        ws.send("")
        transcript_parts = []

        print("Получаем результаты...")
        while True:
            message = ws.recv()
            response = json.loads(message)

            if response.get("error_code") is not None:
                error_msg = f"{response['error_code']}: {response.get('error_message', 'Неизвестная ошибка')}"
                raise RuntimeError(f"Ошибка Soniox API: {error_msg}")

            for token in response.get("tokens", []):
                if token.get("is_final") and token.get("text"):
                    transcript_parts.append(token["text"])

            if response.get("finished"):
                break

        transcript = "".join(transcript_parts)
        safe_print(f"Transcription complete: {transcript}")
        return transcript

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/questionnaire')
def questionnaire():
    return render_template('questionnaire.html')

@app.route('/get-medicaments', methods=['GET'])
def get_medicaments():
    """Отдаем список всех лекарств для автодополнения"""
    try:
        medicaments = get_all_medicaments()
        medicaments.sort()
        return jsonify({
            'medicaments': medicaments,
            'count': len(medicaments)
        })
    except Exception as e:
        print(f"Ошибка получения списка лекарств: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/process-audio', methods=['POST'])
def process_audio():
    try:
        if 'audio' not in request.files:
            return jsonify({'error': 'Аудиофайл не передан'}), 400

        audio_file = request.files['audio']
        language = request.form.get('language', 'multi')

        audio_path = os.path.join(UPLOAD_FOLDER, 'recording.wav')
        audio_file.save(audio_path)

        safe_print(f"Распознаем аудио (язык: {language})...")
        transcript = transcribe_with_soniox(audio_path, language=language)
        safe_print(f"Результат: {transcript}")

        os.remove(audio_path)

        return jsonify({
            'transcript': transcript,
            'language': language
        })

    except Exception as e:
        print(f"Ошибка обработки аудио: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/get-ai-response', methods=['POST'])
def get_ai_response():
    try:
        data = request.json
        user_text = data.get('text', '')

        if not user_text:
            return jsonify({'error': 'Текст не передан'}), 400

        if not openai_client:
            return jsonify({
                'error': 'OpenAI API не настроен. Укажите OPENAI_API_KEY.'
            }), 500

        safe_print(f"Спрашиваем у AI: {user_text}")

        response = openai_client.chat.completions.create(
            model="gpt-4",
            messages=[
                {"role": "system", "content": "Ты дружелюбный AI-ассистент. Отвечай естественно и по существу."},
                {"role": "user", "content": user_text}
            ],
            temperature=0.7,
            max_tokens=500
        )

        ai_response = response.choices[0].message.content
        safe_print(f"Ответ AI: {ai_response}")

        return jsonify({
            'response': ai_response
        })

    except Exception as e:
        print(f"Ошибка при обращении к AI: {str(e)}")
        return jsonify({'error': str(e)}), 500

def get_ai_feedback(answers):
    """Отправляем ответы пациента в OpenAI и получаем медицинскую оценку"""
    try:
        prompt = f"""Ты медицинский консультант. На основе ответов пациента дай:
1. Оценку риска для здоровья от 0 до 100 (0 = отлично, 100 = высокий риск)
2. Подробные рекомендации на русском языке

Ответы пациента:
- Вес: {answers.get('1', 'Не указано')}
- ЧСС: {answers.get('2', 'Не указано')}
- Наличие отеков: {answers.get('3', 'Не указано')}
- Статус курения: {answers.get('4', 'Не указано')}
- Сигарет в день: {answers.get('5', 'Не указано')}
- Как прошел день: {answers.get('6', 'Не указано')}
- Принятые лекарства: {answers.get('7', 'Не указано')}

Ответь в JSON формате:
{{
    "score": <число 0-100>,
    "feedback": "<рекомендации на русском>"
}}"""

        response = openai_client.chat.completions.create(
            model="gpt-4",
            messages=[
                {"role": "system", "content": "Ты медицинский консультант, который оценивает состояние пациентов."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.7,
            max_tokens=1000
        )

        result_text = response.choices[0].message.content

        try:
            result = json.loads(result_text)
            return result['score'], result['feedback']
        except json.JSONDecodeError:
            import re
            score_match = re.search(r'"score"\s*:\s*(\d+)', result_text)
            score = int(score_match.group(1)) if score_match else 50
            return score, result_text

    except Exception as e:
        print(f"Ошибка получения оценки от AI: {str(e)}")
        return 50, f"Ошибка при получении обратной связи: {str(e)}"

@app.route('/submit-questionnaire', methods=['POST'])
def submit_questionnaire():
    try:
        data = request.json
        answers = data.get('answers', {})

        if not answers:
            return jsonify({'error': 'Ответы не переданы'}), 400

        print("=" * 50)
        print("Получена анкета:")
        print("=" * 50)

        safe_print("Запрашиваем оценку у AI...")
        ai_score, ai_feedback = get_ai_feedback(answers)
        safe_print(f"Оценка риска: {ai_score}")
        safe_print(f"Рекомендации: {ai_feedback[:100]}...")

        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()

        cursor.execute('''
            INSERT INTO responses (weight, heart_rate, edema, smoking_status, cigarette_count, daily_routine, medications, ai_score, ai_feedback)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            answers.get('1', ''),
            answers.get('2', ''),
            answers.get('3', ''),
            answers.get('4', ''),
            answers.get('5', ''),
            answers.get('6', ''),
            answers.get('7', ''),
            ai_score,
            ai_feedback
        ))

        response_id = cursor.lastrowid
        conn.commit()
        conn.close()

        print(f"Сохранено в базе с ID: {response_id}")
        print("=" * 50)

        return jsonify({
            'success': True,
            'message': 'Анкета успешно обработана',
            'response_id': response_id,
            'score': ai_score
        })

    except Exception as e:
        print(f"Ошибка при обработке анкеты: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/get-feedback/<int:response_id>', methods=['GET'])
def get_feedback(response_id):
    """Получаем сохраненную оценку AI по ID анкеты"""
    try:
        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()

        cursor.execute('''
            SELECT ai_score, ai_feedback, weight, heart_rate, edema, smoking_status, cigarette_count, daily_routine, medications, submission_time
            FROM responses
            WHERE id = ?
        ''', (response_id,))

        result = cursor.fetchone()
        conn.close()

        if not result:
            return jsonify({'error': 'Анкета не найдена'}), 404

        return jsonify({
            'success': True,
            'score': result[0],
            'feedback': result[1],
            'answers': {
                'weight': result[2],
                'heart_rate': result[3],
                'edema': result[4],
                'smoking_status': result[5],
                'cigarette_count': result[6],
                'daily_routine': result[7],
                'medications': result[8]
            },
            'submission_time': result[9]
        })

    except Exception as e:
        print(f"Ошибка получения результатов: {str(e)}")
        return jsonify({'error': str(e)}), 500

if __name__ == '__main__':
    print("=" * 50)
    print("Голосовой AI-ассистент (Soniox + GPT-4)")
    print("=" * 50)
    if SONIOX_API_KEY:
        print("✓ Soniox API настроен")
    else:
        print("✗ Не задан ключ Soniox API")
        print("  Укажите через: export SONIOX_API_KEY=<ваш_ключ>")
    if OPENAI_API_KEY:
        print("✓ OpenAI API настроен")
    else:
        print("✗ Не задан ключ OpenAI API")
        print("  Укажите через: export OPENAI_API_KEY=<ваш_ключ>")
    print("\nЗапускаем сервер...")
    print("Открывайте браузер: http://localhost:5000")
    print("=" * 50)
    app.run(debug=True, port=5000)
