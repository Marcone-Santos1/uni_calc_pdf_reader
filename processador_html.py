import os
import json
import re
import shutil
from bs4 import BeautifulSoup

# --- CONFIGURAÇÃO ---
INPUT_DIR = "html"                # Pasta onde você joga os HTMLs novos
PROCESSED_DIR = "html/processed"  # Pasta para onde vão os HTMLs lidos
OUTPUT_JSON = "questions_data_parsed.json"

def clean_text(text):
    if not text: return ""
    return re.sub(r'\s+', ' ', text).strip()

def extract_metadata(soup):
    """Extrai metadados do cabeçalho da prova"""
    metadata = {}
    info_wrapper = soup.find('div', class_='infoListWrapper')
    
    if info_wrapper:
        tables = info_wrapper.find_all('table', class_='key-valueTable')
        for table in tables:
            rows = table.find_all('tr')
            for row in rows:
                key_node = row.find('th')
                val_node = row.find('td')

                if key_node and val_node:
                    key = clean_text(key_node.get_text()).rstrip(':')
                    val = clean_text(val_node.get_text())

                    if key not in ["Curso", "Teste"]:
                        continue;
                    
                    if key == "Curso":
                        metadata["subject"] = clean_text(val.split(" - ")[0])
                    
                    metadata["week"] = clean_text(val.split(" - ")[0])

    return metadata

def parse_single_file(file_path):
    """Lê um único arquivo HTML e retorna o objeto da prova"""
    print(f"🔍 Lendo: {os.path.basename(file_path)}...")
    
    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
        soup = BeautifulSoup(f, 'html.parser')

    # 1. Metadados
    exam_metadata = extract_metadata(soup)
    
    # 2. Questões
    questions = []
    question_items = soup.find_all('li', class_='liItem')

    for idx, item in enumerate(question_items, 1):
        try:
            details_div = item.find('div', class_='details')
            if not details_div: continue

            # Enunciado
            statement_node = details_div.find('div', class_='vtbegenerated')
            statement_text = ""
            statement_images = []
            
            if statement_node:
                statement_text = clean_text(statement_node.get_text(" ", strip=True))
                statement_images = [img['src'] for img in statement_node.find_all('img') if 'src' in img.attrs]

            # Alternativas
            alternatives = {}
            correct_letter = None
            
            answer_divs = item.find_all('div', class_='reviewQuestionsAnswerDiv')
            letters = ['A', 'B', 'C', 'D', 'E']
            letter_idx = 0
            seen_texts = set()
            
            for ans_div in answer_divs:

                parent_row = ans_div.find_parent('tr')
                if parent_row:
                    label_cell = parent_row.find('td') # Primeira célula
                    if label_cell and "Resposta Selecionada" in label_cell.get_text():
                        continue

                text_div = ans_div.find('div', class_='vtbegenerated')
                if not text_div:
                    label = ans_div.find('label')
                    raw_text = label.get_text(" ", strip=True) if label else ""
                else:
                    raw_text = text_div.get_text(" ", strip=True)
                
                clean_alt_text = clean_text(raw_text)
                
                if not clean_alt_text or clean_alt_text in seen_texts:
                    continue
                seen_texts.add(clean_alt_text)
                
                current_letter = letters[letter_idx] if letter_idx < len(letters) else f"Alt_{letter_idx}"
                alternatives[current_letter] = clean_alt_text
                
                # Verifica resposta correta (ícone ou classe)
                if ans_div.find('img', alt="Correta") or ans_div.find('img', src=re.compile(r'check\.gif|grade-correct', re.I)):
                    correct_letter = current_letter
                

                # 3. NOVO: Justificativa (Feedback)
                feedback_text = ""
                # Procura pelo label "Comentário da resposta:"
                feedback_label = details_div.find('span', class_='label', string=re.compile(r"Comentário da resposta", re.I))
                
                if feedback_label:
                    # O texto está na célula (td) vizinha
                    parent_td = feedback_label.find_parent('td')
                    if parent_td:
                        value_td = parent_td.find_next_sibling('td')
                        if value_td:
                            feedback_text = clean_text(value_td.get_text(" ", strip=True))

                letter_idx += 1

            questions.append({
                "number": idx,
                "title": statement_text[:150] + "...",
                "statement": statement_text,
                "alternatives": alternatives,
                "correctAnswer": correct_letter,
                "images": statement_images,
                "feedback": feedback_text,
                "metadata": exam_metadata
            })

        except Exception as e:
            print(f"   ⚠️ Erro na Q{idx}: {e}")

    return {
        "source_file": os.path.basename(file_path),
        "questions": questions
    }

def main():
    # 1. Garante que as pastas existem
    if not os.path.exists(INPUT_DIR):
        os.makedirs(INPUT_DIR)
        print(f"📁 Pasta '{INPUT_DIR}' criada. Coloque seus HTMLs lá!")
        return

    if not os.path.exists(PROCESSED_DIR):
        os.makedirs(PROCESSED_DIR)

    # 2. Carrega o banco de dados atual (para não perder o que já foi feito)
    current_database = []
    if os.path.exists(OUTPUT_JSON):
        try:
            with open(OUTPUT_JSON, 'r', encoding='utf-8') as f:
                current_database = json.load(f)
                # Garante que é uma lista (caso o arquivo antigo fosse um objeto único)
                if isinstance(current_database, dict):
                    current_database = [current_database]
        except json.JSONDecodeError:
            print("⚠️ JSON existente corrompido ou vazio. Iniciando novo banco.")
            current_database = []

    # 3. Processa arquivos
    files_processed_count = 0
    
    for filename in os.listdir(INPUT_DIR):
        if not filename.endswith(".html"): 
            continue
            
        file_path = os.path.join(INPUT_DIR, filename)
        
        try:
            # Processa
            exam_data = parse_single_file(file_path)
            
            if exam_data['questions']:
                current_database.append(exam_data)
                
                # Move para processados
                shutil.move(file_path, os.path.join(PROCESSED_DIR, filename))
                print(f"   ✅ Sucesso! Movido para '{PROCESSED_DIR}'")
                files_processed_count += 1
            else:
                print(f"   ⚠️ Arquivo lido mas sem questões encontradas. Não movido.")

        except Exception as e:
            print(f"   ❌ Erro fatal no arquivo {filename}: {e}")

    # 4. Salva o banco atualizado
    if files_processed_count > 0:
        with open(OUTPUT_JSON, 'w', encoding='utf-8') as f:
            json.dump(current_database, f, indent=2, ensure_ascii=False)
        print(f"\n💾 Banco de dados atualizado com {files_processed_count} novas provas.")
    else:
        print("\n💤 Nenhum arquivo novo processado.")

if __name__ == "__main__":
    main()