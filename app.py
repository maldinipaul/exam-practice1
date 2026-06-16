# -*- coding: utf-8 -*-
import os, json, re, uuid
from flask import Flask, request, jsonify, render_template

# 尝试导入各解析器
HAS_DOCX = False
try:
    from docx import Document
    HAS_DOCX = True
except: pass

HAS_PDF = False
try:
    import pdfplumber
    HAS_PDF = True
except: pass

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['TEMPLATES_AUTO_RELOAD'] = True
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

QUESTIONS_FILE = 'questions.json'
questions_db = {}

def load_questions():
    global questions_db
    if os.path.exists(QUESTIONS_FILE):
        with open(QUESTIONS_FILE, 'r', encoding='utf-8') as f:
            questions_db = {q['id']: q for q in json.load(f)}

def save_questions():
    with open(QUESTIONS_FILE, 'w', encoding='utf-8') as f:
        json.dump(list(questions_db.values()), f, ensure_ascii=False, indent=2)


# ========== DOCX 解析 ==========

def extract_docx_text(filepath):
    return [p.text.strip() for p in Document(filepath).paragraphs if p.text.strip()]

def parse_docx(filepath, source_name):
    lines = extract_docx_text(filepath)
    questions = []
    start = 0
    for i, line in enumerate(lines):
        s = line.strip()
        if s.isascii() and len(s) >= 2 and s[0].isalpha() and s[1:].isdigit():
            start = i + 1
            break
    i = start
    while i < len(lines):
        line = lines[i].strip()
        if not (line and line[0].isdigit()):
            i += 1; continue
        m = re.match(r'^(\d+)\s*[.)、]\s*(.*)', line)
        if not m:
            i += 1; continue
        q_text = m.group(2).strip()
        has_q_sig = '?' in q_text or '？' in q_text or '（）' in q_text or '（）' in q_text
        if not has_q_sig and len(q_text) < 8:
            i += 1; continue
        options, answer = [], ''
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if nxt and nxt[0].isdigit() and re.match(r'^\d+\s*[.)、]', nxt):
                break
            om = re.match(r'^([A-Ea-e])\s*[.．、]\s*(.*)', nxt)
            if om:
                options.append(om.group(1).upper() + '. ' + om.group(2).strip())
                i += 1; continue
            idx = nxt.find('【参考答案】')
            if idx >= 0:
                answer = nxt[idx + 6:].strip()
                i += 1; continue
            if nxt.startswith('【'):
                i += 1; continue
            i += 1
        if q_text and len(q_text) > 3:
            qid = uuid.uuid4().hex[:8]
            q_type = 'choice' if len(options) >= 2 else 'qa'
            if answer.strip() in '√×✓✔✕✗○':
                q_type = 'truefalse'
            questions.append({
                'id': qid, 'type': q_type, 'question': q_text,
                'options': options, 'answer': answer,
                'source': source_name,
                'stats': {'correct': 0, 'incorrect': 0, 'practiced': 0}
            })
    return questions


# ========== PDF 解析 ==========

def parse_pdf(filepath, source_name):
    pdf = pdfplumber.open(filepath)
    # 合并所有页文本
    all_lines = []
    for page in pdf.pages:
        text = page.extract_text()
        if text:
            all_lines.extend(text.split('\n'))
    pdf.close()

    questions = []
    i = 0
    while i < len(all_lines):
        line = all_lines[i].strip()
        # 匹配: "1. (单选题)xxx" 或 "21. (多选题)xxx"
        m = re.match(r'^(\d+)\s*\.\s*\((单选|多选)题[^)]*\)\s*(.*)', line)
        if not m:
            i += 1; continue
        q_num = int(m.group(1))
        q_subtype = m.group(2)  # 单选题 or 多选题
        q_text = m.group(3).strip()
        # 清理尾随的 "AI讲解"
        if q_text.endswith('AI讲解'):
            q_text = q_text[:-4].strip()

        options = []
        answer = ''
        i += 1
        # 收集选项和答案
        while i < len(all_lines):
            nxt = all_lines[i].strip()
            # 下一题
            if re.match(r'^\d+\s*\.\s*\((?:单|多)选题[^)]*\)', nxt):
                break
            if re.match(r'^二[.、]\s*多选', nxt) or re.match(r'^一[.、]\s*单选', nxt):
                i += 1; continue
            # 选项
            om = re.match(r'^([A-E])\s*[.．、]\s*(.*)', nxt)
            if om and len(nxt) < 100:
                options.append(om.group(1) + '. ' + om.group(2).strip())
                i += 1; continue
            # 答案行: "我的答案:X 正确答案:X"
            am = re.search(r'正确答案[:：]\s*([A-E\s]+)', nxt)
            if am:
                answer = am.group(1).strip().replace(' ', '')
                i += 1; continue
            # 跳过 "AI讲解" 行
            if nxt == 'AI讲解' or nxt.startswith('答案解析'):
                i += 1; continue
            # 跳过分数行、题型标题等
            if re.match(r'^[一二三四]、', nxt) or nxt.endswith('分'):
                i += 1; continue
            # 其他未知行
            i += 1

        if q_text and len(q_text) > 3:
            qid = uuid.uuid4().hex[:8]
            q_type = 'choice'
            # 多选题：答案含多个字母
            if '多选' in q_subtype or (len(answer) > 1 and all(c.isalpha() for c in answer)):
                q_type = 'multichoice'
            questions.append({
                'id': qid, 'type': q_type, 'question': q_text,
                'options': options, 'answer': answer,
                'source': source_name,
                'stats': {'correct': 0, 'incorrect': 0, 'practiced': 0}
            })
    return questions


# ========== 路由 ==========

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/questions')
def get_questions():
    qtype = request.args.get('type', '')
    src = request.args.get('source', '')
    results = list(questions_db.values())
    if qtype: results = [q for q in results if q['type'] == qtype]
    if src:
        results = [q for q in results if q['source'] == src]
    public = []
    for q in results:
        item = dict(q)
        item.pop('answer', None)
        item['hasAnswer'] = bool(q.get('answer', ''))
        public.append(item)
    return jsonify(public)

@app.route('/api/questions/<qid>/answer')
def get_answer(qid):
    q = questions_db.get(qid)
    if not q: return jsonify({'error': '不存在'}), 404
    return jsonify({'id': qid, 'answer': q.get('answer', '')})

@app.route('/api/questions/<qid>/stats', methods=['POST'])
def update_stats(qid):
    q = questions_db.get(qid)
    if not q: return jsonify({'error': '不存在'}), 404
    data = request.get_json()
    if 'correct' in data:
        q['stats']['correct'] += 1 if data['correct'] else 0
        q['stats']['incorrect'] += 0 if data['correct'] else 1
        q['stats']['practiced'] += 1
        save_questions()
    return jsonify({'ok': True})

@app.route('/api/import', methods=['POST'])
def import_doc():
    if 'file' not in request.files:
        return jsonify({'error': '请选择文件'}), 400
    f = request.files['file']
    fn = f.filename.lower()
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], f.filename)
    f.save(filepath)

    if fn.endswith('.docx'):
        if not HAS_DOCX:
            return jsonify({'error': '缺少 python-docx'}), 500
        try:
            parsed = parse_docx(filepath, f.filename)
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    elif fn.endswith('.pdf'):
        if not HAS_PDF:
            return jsonify({'error': '缺少 pdfplumber'}), 500
        try:
            parsed = parse_pdf(filepath, f.filename)
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    else:
        return jsonify({'error': '仅支持 .docx 和 .pdf'}), 400

    if not parsed:
        return jsonify({'error': '未能解析出题目'}), 400
    added = 0
    for q in parsed:
        if not any(ex['question'] == q['question'] and ex['source'] == q['source'] for ex in questions_db.values()):
            questions_db[q['id']] = q
            added += 1
    save_questions()
    return jsonify({'ok': True, 'added': added, 'total': len(parsed)})

@app.route('/api/sources')
def get_sources():
    return jsonify(sorted(set(q['source'] for q in questions_db.values())))

@app.route('/api/stats')
def get_stats():
    total = len(questions_db)
    practiced = sum(1 for q in questions_db.values() if q['stats']['practiced'] > 0)
    correct = sum(q['stats']['correct'] for q in questions_db.values())
    incorrect = sum(q['stats']['incorrect'] for q in questions_db.values())
    return jsonify({'total': total, 'practiced': practiced, 'correct': correct, 'incorrect': incorrect,
                    'sources': sorted(set(q['source'] for q in questions_db.values()))})

@app.route('/api/clear', methods=['POST'])
def clear_questions():
    questions_db.clear()
    save_questions()
    return jsonify({'ok': True})



@app.route('/api/delete-source', methods=['POST'])
def delete_source():
    data = request.get_json() or {}
    source_name = data.get('source', '')
    if not source_name:
        return jsonify({'error': '请指定来源名称'}), 400
    to_delete = [qid for qid, q in questions_db.items() if q.get('source') == source_name]
    for qid in to_delete:
        del questions_db[qid]
    save_questions()
    return jsonify({'ok': True, 'deleted': len(to_delete)})

if __name__ == '__main__':
    load_questions()
    print(f'已加载 {len(questions_db)} 道题目')
    print(f'解析器: DOCX={HAS_DOCX} PDF={HAS_PDF}')
    print(f'启动: http://127.0.0.1:5000')
    app.run(debug=False, host='0.0.0.0', port=5000)
