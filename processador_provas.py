import fitz  # PyMuPDF
import re
import json
import base64
from pathlib import Path

# --- CONFIGURAÇÃO ---
GABARITO_PATH = "pdfs/GABARITO_UNIVESP.pdf"
CADERNO_PATH = "pdfs/CADERNO_UNIVESP.pdf"
OUTPUT_FILE = "questions_data_python_2021_2_comp.json"

def extract_answers(pdf_path: str) -> dict:
    """
    Lê o PDF de gabarito e retorna um dict {1: 'A', 2: 'C'...}
    """
    print(f"📑 Processando Gabarito: {pdf_path}")
    doc = fitz.open(pdf_path)
    text = ""
    for page in doc:
        text += page.get_text()
    
    # Regex para capturar padrões como "$1-E$", "1-E", "01 - E"
    # O padrão da Univesp no seu arquivo parece ser "$1-E$"
    regex = r'["$]?(\d{1,3})\s*[-–=]\s*([A-E])["$]?'
    
    matches = re.findall(regex, text, re.IGNORECASE)
    answer_map = {int(num): letter.upper() for num, letter in matches}
    
    print(f"✅ {len(answer_map)} respostas encontradas no gabarito.")
    return answer_map

def extract_questions_with_images(pdf_path: str, answers: dict) -> list:
    """
    Percorre o PDF, identifica as questões visualmente, tira print e salva.
    """
    print(f"📸 Processando Caderno de Questões (Modo Visual): {pdf_path}")
    doc = fitz.open(pdf_path)
    questions_data = []

    # Regex para encontrar o cabeçalho da questão no texto (ex: "QUESTÃO 01")
    question_regex = re.compile(r"QUESTÃO\s+(\d{1,3})")

    for page_num, page in enumerate(doc):
        # 1. Localizar onde estão as "QUESTÃO XX" na página
        # get_text("words") retorna lista de [x0, y0, x1, y1, "texto", block_no, line_no, word_no]
        words = page.get_text("words")
        
        found_headers = []
        
        for i in range(len(words) - 1):
            curr_word = words[i][4]
            next_word = words[i+1][4]
            
            # Verifica se formou "QUESTÃO" + "Número"
            combined = f"{curr_word} {next_word}"
            match = question_regex.match(combined.upper())
            
            if match:
                q_num = int(match.group(1))
                # Guarda o número e a coordenada Y inicial (topo da palavra QUESTÃO)
                # words[i][1] é o y0 (top)
                found_headers.append({
                    "number": q_num,
                    "rect": fitz.Rect(words[i][:4]), # O retângulo da palavra "QUESTÃO"
                    "x": words[i][0],
                    "y": words[i][1]
                })

        # 2. Ordenar cabeçalhos pela posição visual
        # A Vunesp usa 2 colunas. Ordenamos primeiro pela Coluna (X), depois pela Linha (Y)
        # Se X < largura_pagina/2 está na esquerda.
        page_width = page.rect.width
        found_headers.sort(key=lambda q: (1 if q['x'] > page_width/2 else 0, q['y']))

        # 3. Criar os recortes (Crops)
        for i, q_header in enumerate(found_headers):
            q_num = q_header['number']
            
            # Definir o TOPO do recorte (um pouco acima da palavra QUESTÃO)
            y_top = max(0, q_header['y'] - 10)
            
            # Definir a LARGURA (Coluna esquerda ou direita)
            if q_header['x'] < page_width / 2:
                # Coluna Esquerda
                x0, x1 = 0, page_width / 2
            else:
                # Coluna Direita
                x0, x1 = page_width / 2, page_width

            # Definir a BASE (y_bottom) do recorte
            # É o y_top da próxima questão nesta mesma coluna, ou o fim da página
            y_bottom = page.rect.height - 50 # Margem padrão do rodapé
            
            # Procura se tem uma próxima questão NESTA página e NESTA coluna
            for next_q in found_headers[i+1:]:
                # Se a próxima questão estiver na mesma coluna (aproximadamente mesmo X)
                if abs(next_q['x'] - q_header['x']) < 100: 
                    y_bottom = next_q['y'] - 10
                    break
            
            # Criar o Retângulo de Recorte
            clip_rect = fitz.Rect(x0, y_top, x1, y_bottom)
            
            # --- EXTRAÇÃO DE TEXTO (Para indexação/SEO) ---
            text_content = page.get_text("text", clip=clip_rect)
            # Limpeza básica do texto
            text_content = text_content.replace('\n', ' ').strip().split('\t ')[1:][0]
            
            # Tenta separar enunciado das alternativas para o JSON
            statement = text_content
            alternatives = []
            if "(A)" in text_content:
                parts = text_content.split("(A)")
                statement = parts[0].strip()
         
                regex = r'\(([A-E])\)\s*([\s\S]*?)(?=\s*\([A-E]\)|$)'
                matches = re.findall(regex, text_content, re.IGNORECASE)
                alternatives = {num: letter.upper() for num, letter in matches}

            # --- GERAÇÃO DA IMAGEM (SNAPSHOT) ---
            # Zoom de 2x para alta qualidade (Retina)
            matrix = fitz.Matrix(2, 2) 
            pix = page.get_pixmap(matrix=matrix, clip=clip_rect)
            
            # Converter para Base64
            img_bytes = pix.tobytes("png")
            base64_str = base64.b64encode(img_bytes).decode("utf-8")
            base64_final = f"data:image/png;base64,{base64_str}"

            questions_data.append({
                "number": q_num,
                "title": statement[:150] + "...",
                "statement": statement, # Resumo para SEO
                "correctAnswer": answers.get(q_num),
                "image": base64_final,
                "alternatives": alternatives,
            })
            
            print(f"   > Questão {q_num} processada.")

    # Ordenar pelo número da questão (segurança final)
    # questions_data.sort(key=lambda x: x['number'])
    return questions_data

def main():
    if not Path(GABARITO_PATH).exists() or not Path(CADERNO_PATH).exists():
        print("❌ Erro: Arquivos PDF não encontrados na pasta 'pdfs/'.")
        return

    answers = extract_answers(GABARITO_PATH)
    data = extract_questions_with_images(CADERNO_PATH, answers)

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    print(f"\n🎉 Sucesso! {len(data)} questões exportadas para {OUTPUT_FILE}")
    print("Dica: Use este JSON no seu seed do Prisma.")

if __name__ == "__main__":
    main()