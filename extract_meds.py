# Временный скрипт для извлечения названий лекарств из docx файла
# Уже не используется - все лекарства перенесены в medicaments_vocabulary.py
# Можно удалить этот файл

from docx import Document

doc = Document('СПИСОК ЛЕКАРСТВ (2).docx')

with open('medicaments_list.txt', 'w', encoding='utf-8') as f:
    for para in doc.paragraphs:
        if para.text.strip():
            f.write(para.text.strip() + '\n')

print("Готово!")
