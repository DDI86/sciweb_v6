import os
import uuid
import random
from io import BytesIO
from flask import Flask, render_template, request, session, send_file, flash
from PIL import Image, ImageDraw, ImageFont
import numpy as np
import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt

app = Flask(__name__)
def get_secret_key():
    env_key = os.environ.get('FLASK_SECRET_KEY')
    if env_key:
        return env_key
    key_file = os.path.join(app.root_path, '.secret_key')
    if not os.path.exists(key_file):
        with open(key_file, 'wb') as f:
            f.write(os.urandom(24))
    with open(key_file, 'rb') as f:
        return f.read()

app.secret_key = get_secret_key()

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp', 'bmp'}
RESULTS_DIR = os.path.join(app.root_path, 'static', 'results')
os.makedirs(RESULTS_DIR, exist_ok=True)

def allowed_file(filename: str) -> bool:
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def cleanup_old_files(max_files=30):
    files = [os.path.join(RESULTS_DIR, f) for f in os.listdir(RESULTS_DIR)]
    if len(files) > max_files:
        files.sort(key=os.path.getmtime)
        for old_file in files[:-max_files]:
            try:
                os.remove(old_file)
            except OSError:
                pass

def generate_color_histogram(img: Image.Image, save_path: str, title: str):
    """Построение RGB-гистограммы, исключая прозрачные углы после поворота."""
    rgba = img.convert('RGBA')
    arr = np.array(rgba)
    # только непрозрачные пиксели самого изображения
    mask = arr[:, :, 3] > 0
    valid_pixels = arr[mask]

    r_hist, _ = np.histogram(valid_pixels[:, 0], bins=256, range=(0, 256))
    g_hist, _ = np.histogram(valid_pixels[:, 1], bins=256, range=(0, 256))
    b_hist, _ = np.histogram(valid_pixels[:, 2], bins=256, range=(0, 256))

    plt.figure(figsize=(6, 3.8), dpi=100)
    plt.plot(r_hist, color='#e74c3c', label='Red (Красный)', linewidth=1.5)
    plt.plot(g_hist, color='#2ecc71', label='Green (Зелёный)', linewidth=1.5)
    plt.plot(b_hist, color='#3498db', label='Blue (Синий)', linewidth=1.5)

    plt.title(title, fontsize=11, fontweight='bold')
    plt.xlabel('Интенсивность пикселя (0–255)', fontsize=9)
    plt.ylabel('Количество пикселей', fontsize=9)
    plt.xlim([0, 255])
    plt.grid(True, linestyle='--', alpha=0.5)
    plt.legend(loc='upper right', fontsize=8)
    plt.tight_layout()
    plt.savefig(save_path)
    plt.close()

@app.route('/captcha.png')
def captcha_image():
    a = random.randint(1, 15)
    b = random.randint(1, 15)
    session['captcha_answer'] = str(a + b)
    text = f"{a} + {b} = ?"

    img = Image.new('RGB', (150, 46), color=(245, 247, 250))
    draw = ImageDraw.Draw(img)

    for _ in range(6):
        draw.line(
            [(random.randint(0, 150), random.randint(0, 46)),
             (random.randint(0, 150), random.randint(0, 46))],
            fill=(180, 190, 205), width=1
        )
    for _ in range(40):
        draw.point((random.randint(0, 150), random.randint(0, 46)), fill=(140, 150, 165))

    font = ImageFont.load_default(size=22)
    draw.text((22, 10), text, fill=(33, 37, 41), font=font)

    buf = BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    return send_file(buf, mimetype='image/png')

@app.route('/', methods=['GET', 'POST'])
def index():
    result_data = None
    angle_val = 45

    if request.method == 'POST':
        user_captcha = request.form.get('captcha', '').strip()
        expected_captcha = session.get('captcha_answer')

        if not expected_captcha or user_captcha != expected_captcha:
            flash('Ошибка проверки: неверный ответ на капчу!', 'danger')
            return render_template('index.html', result=None, angle=angle_val)

        file = request.files.get('image')
        if not file or file.filename == '':
            flash('Пожалуйста, выберите файл изображения.', 'warning')
            return render_template('index.html', result=None, angle=angle_val)

        if not allowed_file(file.filename):
            flash('Недопустимый формат файла! Разрешены только PNG, JPG, JPEG, WEBP, BMP.', 'danger')
            return render_template('index.html', result=None, angle=angle_val)

        try:
            angle_val = float(request.form.get('angle', 0))
        except ValueError:
            flash('Угол поворота должен быть числом (например: 45 или -90).', 'danger')
            return render_template('index.html', result=None, angle=angle_val)

        try:
            cleanup_old_files()
            uid = uuid.uuid4().hex[:10]

            orig_img = Image.open(file.stream).convert('RGBA')
            orig_filename = f"orig_{uid}.png"
            orig_img.save(os.path.join(RESULTS_DIR, orig_filename), format='PNG')

            # При повороте в RGBA оставляет углы прозрачными
            rotated_img = orig_img.rotate(angle_val, expand=True, resample=Image.Resampling.BICUBIC)
            rot_filename = f"rot_{uid}.png"
            rotated_img.save(os.path.join(RESULTS_DIR, rot_filename), format='PNG')

            hist_orig_filename = f"hist_orig_{uid}.png"
            hist_rot_filename = f"hist_rot_{uid}.png"

            generate_color_histogram(
                orig_img,
                os.path.join(RESULTS_DIR, hist_orig_filename),
                'Распределение цветов (Исходное)'
            )
            generate_color_histogram(
                rotated_img,
                os.path.join(RESULTS_DIR, hist_rot_filename),
                f'Распределение цветов (Поворот на {angle_val}°)'
            )

            result_data = {
                'orig_img': f"results/{orig_filename}",
                'rot_img': f"results/{rot_filename}",
                'hist_orig': f"results/{hist_orig_filename}",
                'hist_rot': f"results/{hist_rot_filename}",
                'angle': angle_val,
                'orig_size': f"{orig_img.width}x{orig_img.height}",
                'rot_size': f"{rotated_img.width}x{rotated_img.height}"
            }
            session.pop('captcha_answer', None)

        except Exception as e:
            flash(f'Ошибка при обработке изображения: {e}', 'danger')

    return render_template('index.html', result=result_data, angle=angle_val)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=os.environ.get('FLASK_DEBUG', 'false').lower() == 'true')
