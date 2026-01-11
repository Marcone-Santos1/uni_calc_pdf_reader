import fitz  # PyMuPDF
import re
import json
import base64
from pathlib import Path

# --- CONFIGURAÇÃO ---
GABARITO_PATH = "pdfs/GABARITO_UNIVESP.pdf"
CADERNO_PATH = "pdfs/CADERNO_UNIVESP.pdf"
OUTPUT_FILE = "jsons/questions_data_python_2018_2.json"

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
    print(f"📸 Processando Caderno (Modo Visual Otimizado): {pdf_path}")
    doc = fitz.open(pdf_path)
    questions_data = []

    # Regex para capturar cabeçalhos (ex: "QUESTÃO 01")
    question_regex = re.compile(r"QUESTÃO\s+(\d{1,3})", re.IGNORECASE)

    for page_num, page in enumerate(doc):
        # 1. Analisar a estrutura da página em BLOCOS (mais seguro que palavras soltas)
        blocks = page.get_text("blocks") # Retorna (x0, y0, x1, y1, "texto", block_no, block_type)
        page_width = page.rect.width
        page_height = page.rect.height
        
        found_headers = []

        # Varre os blocos procurando "QUESTÃO XX"
        for b in blocks:
            text = b[4].strip()
            # Verifica se o bloco começa com "QUESTÃO" (evita pegar menções no meio do texto)
            match = question_regex.search(text.upper())
            if match:
                q_num = int(match.group(1))
                found_headers.append({
                    "number": q_num,
                    "x": b[0], # X inicial do bloco
                    "y": b[1], # Y inicial do bloco
                    "x1": b[2], # X final
                    "y1": b[3]  # Y final
                })

        # 2. Ordenação Geográfica (Esquerda -> Direita, Cima -> Baixo)
        # Define coluna esquerda se x < metade da página
        found_headers.sort(key=lambda q: (1 if q['x'] > page_width/2 else 0, q['y']))

        # 3. Criar os Recortes
        for i, q_header in enumerate(found_headers):
            q_num = q_header['number']
            
            # --- DEFINE O TOPO (Y_TOP) ---
            # Sobe 5 pixels para dar respiro
            y_top = max(0, q_header['y'] - 5)

            # --- DEFINE A LARGURA (X0, X1) ---
            if q_header['x'] < page_width / 2:
                # Coluna Esquerda
                x0 = 0
                x1 = page_width / 2
                is_left_col = True
            else:
                # Coluna Direita
                x0 = page_width / 2
                x1 = page_width
                is_left_col = False

            # --- DEFINE A BASE (Y_BOTTOM) ---
            # O padrão é ir até o fim da página (menos margem do rodapé)
            y_bottom = page_height - 60 

            # Tenta achar a PRÓXIMA questão que esteja na MESMA coluna
            for next_q in found_headers[i+1:]:
                next_is_left = next_q['x'] < page_width / 2
                
                if next_is_left == is_left_col:
                    # Achou a próxima questão na mesma coluna! O corte termina antes dela.
                    y_bottom = next_q['y'] - 10
                    break
            
            # 

            # Segurança: Se o recorte ficou com altura negativa ou muito pequena, pula
            if y_bottom <= y_top + 20:
                y_bottom = y_top + 100 # Força um tamanho mínimo

            clip_rect = fitz.Rect(x0, y_top, x1, y_bottom)

            # --- EXTRAÇÃO DE TEXTO ---
            raw_text = page.get_text("text", clip=clip_rect)
            
            # Limpeza do texto (Remove "QUESTÃO 01" e quebras de linha estranhas)
            clean_text = raw_text.replace('\n', ' ').strip()
            # Remove o próprio cabeçalho "QUESTÃO XX" do texto, se aparecer no início
            clean_text = re.sub(r'^QUESTÃO\s+\d+\s*', '', clean_text, flags=re.IGNORECASE).strip()

            # --- EXTRAÇÃO DE ALTERNATIVAS ---
            alternatives = {}
            # Regex robusta para capturar (A) Texto... (B) Texto...
            alt_matches = re.findall(r'\(([A-E])\)\s*([\s\S]*?)(?=\s*\([A-E]\)|$)', clean_text)
            
            for letter, content in alt_matches:
                alternatives[letter] = content.strip()

            # O enunciado é tudo o que vem antes da primeira alternativa (A)
            statement = clean_text.split('(A)')[0].strip()

            # --- GERAÇÃO DA IMAGEM ---
            matrix = fitz.Matrix(2, 2) # Zoom 2x
            pix = page.get_pixmap(matrix=matrix, clip=clip_rect)
            img_bytes = pix.tobytes("png")
            base64_str = base64.b64encode(img_bytes).decode("utf-8")
            base64_final = f"data:image/png;base64,{base64_str}"

            questions_data.append({
                "source": pdf_path,
                "number": q_num,
                "title": statement[:150] + "...",
                "statement": statement, # Resumo para SEO
                "correctAnswer": answers.get(q_num),
                "image": base64_final,
                "alternatives": alternatives,
            })
            
            print(f"   > Questão {q_num} processada (Altura corte: {int(y_bottom - y_top)}px)")

    return questions_data

def main():
    if not Path(GABARITO_PATH).exists() or not Path(CADERNO_PATH).exists():
        print("❌ Erro: Arquivos PDF não encontrados.")
        return

    answers = extract_answers(GABARITO_PATH)
    data = extract_questions_with_images(CADERNO_PATH, answers)

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    print(f"\n🎉 Sucesso! {len(data)} questões salvas em {OUTPUT_FILE}")

if __name__ == "__main__":
    main()