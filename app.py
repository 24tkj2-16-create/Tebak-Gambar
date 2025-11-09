"""
Flask-based "Tebak Gambar" web app (single-file).  

File: app.py (this file)

Features:
- Uses a CSV file `answers.csv` with columns: filename,answer,hint
  - If a filename is missing from CSV, the fallback answer is the filename (without ext), underscores/dashes -> spaces.
- Serves images from `static/images/`.
- Hint button: shows textual hint (from CSV) and a blurred image (generated on the fly). Server records that hint was used for that image in the user's session so hint usage penalizes score.
- 15-second timer per image (client-side). When time runs out, the correct answer is revealed and the app moves on.
- Score tracking stored in session (so it persists while browser session is open).
- Ready to run locally and easy to deploy to free hosts (Replit, Render, Railway, Deta, etc.).

Setup:
1. Create project folder and put this file `app.py` inside.
2. Create `static/images/` and put image files there (jpg/png/webp).
3. Create `answers.csv` in the same folder as this script with header row:

   filename,answer,hint

   Example rows:
   cat.jpg,Cat,A small domesticated feline
   sunset-01.png,Sunset,Often orange and pink

   You may omit a file from CSV; the app will use the filename as the answer.
4. Install dependencies: `pip install Flask Pillow`.
5. Run: `python app.py` and open http://127.0.0.1:5000.

Security note: This is a demo app; do not use as-is for untrusted public production without hardening.
"""

from flask import Flask, jsonify, request, send_file, render_template_string, abort, session, redirect, url_for
import os
import csv
import io
from PIL import Image, ImageFilter
from werkzeug.utils import safe_join
from datetime import timedelta

# Configuration
IMAGE_FOLDER = os.path.join('static', 'images')
ALLOWED_EXTS = ('.png', '.jpg', '.jpeg', '.gif', '.webp')
ANSWERS_CSV = 'answers.csv'
TIMER_SECONDS = 15
SECRET_KEY = os.environ.get('FLASK_SECRET_KEY', 'change_me_to_a_random_secret_in_prod')

app = Flask(__name__)
app.secret_key = SECRET_KEY
# keep session for a reasonable time for demo
app.permanent_session_lifetime = timedelta(days=7)
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0  # disable caching for development

# Load answers.csv into a dictionary
# Mapping: filename -> {answer: str, hint: str}
answers = {}

if os.path.exists(ANSWERS_CSV):
    try:
        with open(ANSWERS_CSV, newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                fn = (row.get('filename') or '').strip()
                if not fn:
                    continue
                ans = (row.get('answer') or '').strip()
                hint = (row.get('hint') or '').strip()
                answers[fn] = {'answer': ans, 'hint': hint}
    except Exception as e:
        print('Warning: failed to read answers.csv:', e)
else:
    print('No answers.csv found — filenames will be used as fallback answers.')


def list_images():
    """Return list of image filenames in IMAGE_FOLDER filtered by extensions."""
    if not os.path.isdir(IMAGE_FOLDER):
        return []
    files = [f for f in os.listdir(IMAGE_FOLDER) if f.lower().endswith(ALLOWED_EXTS)]
    files.sort()
    return files


def normalize_answer(s: str) -> str:
    return (s or '').lower().replace('_', ' ').replace('-', ' ').strip()


def get_correct_answer(filename: str) -> str:
    info = answers.get(filename)
    if info and info.get('answer'):
        return info.get('answer')
    return os.path.splitext(filename)[0].replace('_', ' ').replace('-', ' ')


@app.before_request
def make_session_permanent():
    session.permanent = True


@app.route('/')
def index():
    # Single-file HTML template (keeps this repo minimal)
    return render_template_string("""
<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Tebak Gambar - Flask</title>
  <style>
    body { font-family: system-ui, -apple-system, "Segoe UI", Roboto, 'Helvetica Neue', Arial; margin: 0; padding: 0; display:flex; flex-direction:column; height:100vh; }
    header { padding:12px 16px; background:#222; color:#fff; }
    main { flex:1; display:flex; gap:16px; padding:16px; box-sizing:border-box; }
    .left { flex:1; display:flex; flex-direction:column; gap:12px; }
    .image-box { flex:1; display:flex; align-items:center; justify-content:center; background:#111; border-radius:8px; padding:8px; }
    img { max-width:100%; max-height:100%; border-radius:6px; }
    .controls { display:flex; gap:8px; align-items:center; }
    .status { display:flex; gap:12px; align-items:center; }
    .progress { height:10px; background:#ddd; border-radius:8px; overflow:hidden; width:200px; }
    .progress > div { height:100%; width:0%; background:#4caf50; }
    footer { padding:10px 16px; background:#fafafa; border-top:1px solid #eee; }
    .hint-text { font-size:0.95rem; color:#333; }
    button { padding:8px 10px; border-radius:6px; border:1px solid #bbb; background:#fff; cursor:pointer; }
    input[type=text] { padding:8px; border-radius:6px; border:1px solid #bbb; width:300px; }
  </style>
</head>
<body>
  <header>
    <strong>Tebak Gambar (Web)</strong>
    <div style="float:right">Timer: <span id="timer">{{ timer }}</span>s</div>
  </header>
  <main>
    <div class="left">
      <div class="image-box"><img id="main-image" src="" alt="gambar"></div>
      <div class="controls">
        <input id="guess" type="text" placeholder="Ketik tebakan...">
        <button id="submit">Submit</button>
        <button id="hint">Hint</button>
        <button id="skip">Lewati</button>
        <div class="status">Skor: <span id="score">0</span> / <span id="maxscore">0</span></div>
      </div>
      <div style="display:flex; justify-content:space-between; align-items:center; margin-top:8px;">
        <div class="progress" title="Waktu tersisa"><div id="bar"></div></div>
        <div id="progress-text"></div>
      </div>
      <div class="hint-text" id="hint-text" style="margin-top:8px"></div>
    </div>
    <aside style="width:260px">
      <h4>Daftar Gambar</h4>
      <ol id="image-list" style="padding-left:16px"></ol>
    </aside>
  </main>
  <footer>
    <small>Gunakan folder <code>static/images/</code> untuk menaruh gambar. File <code>answers.csv</code> untuk jawaban & hint.</small>
  </footer>

<script>
const TIMER = {{ timer }}; // seconds
let images = [];
let idx = 0;
let timerLeft = TIMER;
let timerInterval = null;
let score = 0;
let maxPoints = 1; // per image

async function fetchImages(){
  const res = await fetch('/api/images');
  const data = await res.json();
  images = data.images;
  document.getElementById('maxscore').innerText = images.length * maxPoints;
  const ol = document.getElementById('image-list');
  ol.innerHTML = '';
  images.forEach((it,i)=>{
    const li = document.createElement('li');
    li.innerText = it;
    ol.appendChild(li);
  });
}

function startTimer(){
  clearInterval(timerInterval);
  timerLeft = TIMER;
  updateTimerUI();
  timerInterval = setInterval(()=>{
    timerLeft -= 0.1;
    if(timerLeft <= 0){
      timerLeft = 0;
      updateTimerUI();
      clearInterval(timerInterval);
      onTimeout();
    } else {
      updateTimerUI();
    }
  }, 100);
}

function updateTimerUI(){
  document.getElementById('timer').innerText = Math.ceil(timerLeft);
  const pct = Math.max(0, Math.min(100, (timerLeft / TIMER)*100));
  document.getElementById('bar').style.width = pct + '%';
  document.getElementById('progress-text').innerText = `${Math.ceil(timerLeft)}s`;
}

async function showCurrentImage(){
  if(idx >= images.length){
    alert('Selesai! Skor akhir: ' + score + '/' + (images.length*maxPoints));
    // reset session-side score via endpoint
    await fetch('/api/reset', {method:'POST'});
    idx = 0; score = 0; // client reset
    document.getElementById('score').innerText = score;
    await fetchImages();
  }
  const filename = images[idx];
  document.getElementById('main-image').src = '/static/images/' + encodeURIComponent(filename) + '?_=' + Date.now();
  document.getElementById('hint-text').innerText = '';
  highlightList(idx);
  startTimer();
}

function highlightList(i){
  const ol = document.getElementById('image-list');
  Array.from(ol.children).forEach((li,ii)=>{
    li.style.fontWeight = ii===i ? '700' : '400';
  });
}

async function onSubmit(){
  const guess = document.getElementById('guess').value.trim();
  const filename = images[idx];
  if(!filename) return;
  const res = await fetch('/api/check', {
    method:'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({filename, guess})
  });
  const data = await res.json();
  handleCheckResult(data);
}

function handleCheckResult(data){
  const elHint = document.getElementById('hint-text');
  if(data.correct){
    score += data.points || 1;
    alert('Benar! Jawaban: ' + data.correct_answer + '
+' + (data.points||1) + ' poin');
    idx += 1;
    document.getElementById('score').innerText = score;
    document.getElementById('guess').value = '';
    showCurrentImage();
  } else {
    alert((data.near? 'Hampir! ':'Salah. ') + 'Jawaban: ' + data.correct_answer);
    idx += 1;
    document.getElementById('guess').value = '';
    showCurrentImage();
  }
}

async function onSkip(){
  if(!confirm('Yakin ingin melewati gambar ini?')) return;
  // reveal correct answer then move on
  const filename = images[idx];
  const res = await fetch('/api/check', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({filename, guess: '__skip__'})});
  const data = await res.json();
  alert('Lewati. Jawaban: ' + data.correct_answer);
  idx += 1; document.getElementById('guess').value = '';
  showCurrentImage();
}

async function onHint(){
  const filename = images[idx];
  if(!filename) return;
  // inform server that hint used for this image in this session
  const res1 = await fetch('/api/use_hint', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({filename})});
  const data1 = await res1.json();
  // fetch textual hint
  const res = await fetch('/api/hint?filename=' + encodeURIComponent(filename));
  if(res.status === 200){
    const data = await res.json();
    document.getElementById('hint-text').innerText = data.hint_text || '(Tidak ada hint teks)';
    // show blurred image by replacing src with /hint/<filename>
    document.getElementById('main-image').src = '/hint/' + encodeURIComponent(filename) + '?_=' + Date.now();
  } else {
    alert('Tidak bisa memuat hint.');
  }
}

async function onTimeout(){
  // treat as incorrect and reveal answer
  const filename = images[idx];
  const res = await fetch('/api/check', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({filename, guess: '__timeout__'})});
  const data = await res.json();
  alert('Waktu habis! Jawaban: ' + data.correct_answer);
  idx += 1; document.getElementById('guess').value = '';
  showCurrentImage();
}

async function init(){
  await fetchImages();
  if(images.length === 0){ alert('Tidak ada gambar di folder static/images/'); return; }
  // fetch current score from server session
  const sres = await fetch('/api/score');
  const sdata = await sres.json();
  score = sdata.score || 0;
  document.getElementById('score').innerText = score;
  showCurrentImage();
}

document.getElementById('submit').addEventListener('click', onSubmit);
document.getElementById('guess').addEventListener('keydown', (e)=>{ if(e.key==='Enter') onSubmit(); });
document.getElementById('skip').addEventListener('click', onSkip);
document.getElementById('hint').addEventListener('click', onHint);

init();
</script>
</body>
</html>
    """, timer=TIMER)


@app.route('/api/images')
def api_images():
    files = list_images()
    return jsonify({'images': files})


@app.route('/api/hint')
def api_hint():
    filename = request.args.get('filename', '')
    if not filename:
        return jsonify({'error': 'missing filename'}), 400
    # return textual hint if any
    info = answers.get(filename, {})
    hint_text = info.get('hint') or ''
    return jsonify({'hint_text': hint_text})


@app.route('/api/use_hint', methods=['POST'])
def api_use_hint():
    data = request.get_json() or {}
    filename = data.get('filename', '')
    if not filename:
        return jsonify({'error':'missing filename'}), 400
    # track in session which filenames had hint used
    used = session.get('hints_used', [])
    if filename not in used:
        used.append(filename)
        session['hints_used'] = used
    return jsonify({'ok': True, 'hints_used': session['hints_used']})


@app.route('/hint/<path:filename>')
def hint_image(filename):
    # Serve a blurred version of the image (generated on the fly)
    # Prevent path traversal
    safe_path = safe_join(IMAGE_FOLDER, filename)
    if not safe_path or not os.path.exists(safe_path):
        abort(404)
    try:
        with Image.open(safe_path) as im:
            im = im.convert('RGBA')
            # resize to reasonable size for speed
            im.thumbnail((1000, 800), Image.LANCZOS)
            blurred = im.filter(ImageFilter.GaussianBlur(radius=10))
            buf = io.BytesIO()
            # choose format based on original extension
            fmt = 'PNG' if filename.lower().endswith('.png') else 'JPEG'
            blurred.save(buf, format=fmt)
            buf.seek(0)
            return send_file(buf, mimetype='image/' + fmt.lower())
    except Exception as e:
        print('Error generating hint image:', e)
        abort(500)


@app.route('/api/check', methods=['POST'])
def api_check():
    data = request.get_json() or {}
    filename = data.get('filename', '')
    guess = (data.get('guess') or '').strip()
    if not filename:
        return jsonify({'error': 'missing filename'}), 400
    correct_answer = get_correct_answer(filename)

    # scoring rules:
    # - full point (1) if guess matches exactly
    # - if player used hint for this filename (recorded in session), points = 0
    # - guess '__skip__' or '__timeout__' -> no points, reveal answer
    # - partial match -> near flag, no points

    if 'score' not in session:
        session['score'] = 0

    if guess in ('__skip__', '__timeout__'):
        return jsonify({'correct': False, 'correct_answer': correct_answer, 'points': 0})

    norm_guess = normalize_answer(guess)
    norm_correct = normalize_answer(correct_answer)

    # check exact
    if norm_guess == norm_correct:
        # check hint penalty
        hints_used = session.get('hints_used', [])
        if filename in hints_used:
            points = 0
        else:
            points = 1
        session['score'] = session.get('score', 0) + points
        session.modified = True
        return jsonify({'correct': True, 'correct_answer': correct_answer, 'points': points})

    # partial-match heuristic
    gwords = set([w for w in norm_guess.split() if w])
    cwords = set([w for w in norm_correct.split() if w])
    if gwords and (gwords <= cwords or cwords <= gwords):
        # no points but considered near
        return jsonify({'correct': False, 'correct_answer': correct_answer, 'points': 0, 'near': True})

    return jsonify({'correct': False, 'correct_answer': correct_answer, 'points': 0})


@app.route('/api/score')
def api_score():
    return jsonify({'score': session.get('score', 0)})


@app.route('/api/reset', methods=['POST'])
def api_reset():
    session.pop('score', None)
    session.pop('hints_used', None)
    return jsonify({'ok': True})


if __name__ == '__main__':
    os.makedirs(IMAGE_FOLDER, exist_ok=True)
    print('Listening on http://127.0.0.1:5000')
    app.run(debug=True)
