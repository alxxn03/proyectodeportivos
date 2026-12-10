import os
import sqlite3
import uuid
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, jsonify, session
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from flask_login import (
    LoginManager,
    UserMixin,
    login_user,
    logout_user,
    login_required,
    current_user
)

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:
    psycopg2 = None
    RealDictCursor = None

app = Flask(__name__)
app.secret_key = 'cecytem3810'

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, 'activate.db')
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'static', 'uploads')
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
DATABASE_URL = os.environ.get('DATABASE_URL', 'postgresql://sportfinder_s2t4_user:Dl5eCAo4hLsURHWe7rr8V4w5xBbKmGv1@dpg-dcd5nogu01pc738gadp0-a/sportfinder_s2t4').strip()
ES_POSTGRES = bool(DATABASE_URL)

if ES_POSTGRES and psycopg2 is None:
    raise RuntimeError("DATABASE_URL está configurada pero falta instalar 'psycopg2-binary'.")

AVATAR_DEFAULT = 'https://cdn-icons-png.flaticon.com/512/149/149071.png'
login_manager = LoginManager()
login_manager.init_app(app)


class Usuario(UserMixin):
    def __init__(self, row):
        self.id = row['id']
        self.nombre = row['nombre']
        self.email = row['email']
        self.foto_perfil = row['foto_perfil'] if row['foto_perfil'] else AVATAR_DEFAULT
        self.creado_en = row['creado_en']


class CursorAdaptado:
    def __init__(self, cursor, es_postgres):
        self._cursor = cursor
        self._es_postgres = es_postgres

    def _adaptar_sql(self, sql):
        if not self._es_postgres:
            return sql
        query = sql.replace('?', '%s')
        query = query.replace('INTEGER PRIMARY KEY AUTOINCREMENT', 'SERIAL PRIMARY KEY')
        query = query.replace('AUTOINCREMENT', '')
        return query

    def execute(self, sql, params=()):
        query = self._adaptar_sql(sql)
        if params:
            self._cursor.execute(query, params)
        else:
            self._cursor.execute(query)
        return self

    def fetchone(self):
        return self._cursor.fetchone()

    def fetchall(self):
        return self._cursor.fetchall()

    @property
    def lastrowid(self):
        if self._es_postgres:
            self._cursor.execute('SELECT LASTVAL()')
            row = self._cursor.fetchone()
            if isinstance(row, dict):
                return list(row.values())[0]
            return row[0] if row else None
        return self._cursor.lastrowid

    @property
    def rowcount(self):
        return self._cursor.rowcount


class ConexionAdaptada:
    def __init__(self, conn, es_postgres):
        self._conn = conn
        self._es_postgres = es_postgres

    def cursor(self):
        if self._es_postgres:
            cur = self._conn.cursor(cursor_factory=RealDictCursor)
        else:
            cur = self._conn.cursor()
        return CursorAdaptado(cur, self._es_postgres)

    def execute(self, sql, params=()):
        cur = self.cursor()
        return cur.execute(sql, params)

    def commit(self):
        self._conn.commit()

    def close(self):
        self._conn.close()


def get_db():
    if ES_POSTGRES:
        conn = psycopg2.connect(DATABASE_URL, sslmode='require')
        return ConexionAdaptada(conn, True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return ConexionAdaptada(conn, False)


@login_manager.user_loader
def load_user(user_id):
    conn = get_db()
    row = conn.execute(
        'SELECT id, nombre, email, foto_perfil, creado_en FROM usuarios WHERE id = ?',
        (user_id,)
    ).fetchone()
    conn.close()
    return Usuario(row) if row else None


@login_manager.unauthorized_handler
def unauthorized():
    return jsonify({'error': 'Debes iniciar sesión para realizar esta acción.'}), 401


def agregar_columna_si_no_existe(cursor, tabla, columna, definicion):
    if ES_POSTGRES:
        cursor.execute('''
            SELECT column_name
            FROM information_schema.columns
            WHERE table_name = ? AND column_name = ?
        ''', (tabla, columna))
        if not cursor.fetchone():
            cursor.execute(f'ALTER TABLE {tabla} ADD COLUMN {columna} {definicion}')
    else:
        cols = [c[1] for c in cursor.execute(f'PRAGMA table_info({tabla})').fetchall()]
        if columna not in cols:
            cursor.execute(f'ALTER TABLE {tabla} ADD COLUMN {columna} {definicion}')


def init_db():
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS usuarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            foto_perfil TEXT DEFAULT '',
            rol TEXT NOT NULL DEFAULT 'usuario',
            creado_en TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    agregar_columna_si_no_existe(cursor, 'usuarios', 'foto_perfil', "TEXT DEFAULT ''")
    agregar_columna_si_no_existe(cursor, 'usuarios', 'rol', "TEXT NOT NULL DEFAULT 'usuario'")

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS deportivos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT NOT NULL,
            direccion TEXT NOT NULL,
            servicios TEXT NOT NULL,
            descripcion TEXT NOT NULL,
            foto_url TEXT,
            usuario_id INTEGER,
            horarios_info TEXT DEFAULT '',
            requisitos_info TEXT DEFAULT '',
            telefono TEXT DEFAULT '',
            creado_en TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    agregar_columna_si_no_existe(cursor, 'deportivos', 'usuario_id', 'INTEGER')
    agregar_columna_si_no_existe(cursor, 'deportivos', 'horarios_info', "TEXT DEFAULT ''")
    agregar_columna_si_no_existe(cursor, 'deportivos', 'requisitos_info', "TEXT DEFAULT ''")
    agregar_columna_si_no_existe(cursor, 'deportivos', 'telefono', "TEXT DEFAULT ''")

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS fotos_deportivo (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            deportivo_id INTEGER NOT NULL,
            foto_url TEXT NOT NULL,
            FOREIGN KEY (deportivo_id) REFERENCES deportivos (id) ON DELETE CASCADE
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS opiniones (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            deportivo_id INTEGER NOT NULL,
            usuario_id INTEGER,
            autor TEXT NOT NULL,
            calificacion INTEGER NOT NULL CHECK (calificacion BETWEEN 1 AND 5),
            comentario TEXT NOT NULL,
            creado_en TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (deportivo_id) REFERENCES deportivos (id) ON DELETE CASCADE
        )
    ''')
    agregar_columna_si_no_existe(cursor, 'opiniones', 'usuario_id', 'INTEGER')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS eventos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            titulo TEXT NOT NULL,
            tipo TEXT NOT NULL,
            lugar TEXT NOT NULL,
            fecha_evento TEXT NOT NULL,
            recompensa TEXT DEFAULT '',
            descripcion TEXT NOT NULL,
            foto_url TEXT DEFAULT '',
            usuario_id INTEGER,
            creado_en TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS rutinas_usuario (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario_id INTEGER NOT NULL UNIQUE,
            objetivo TEXT NOT NULL,
            dias_disponibles TEXT NOT NULL,
            horario TEXT NOT NULL,
            cercania_km REAL DEFAULT 5,
            deportes TEXT NOT NULL,
            canal_recordatorio TEXT DEFAULT 'notificacion',
            telefono_acompanante TEXT DEFAULT '',
            actualizado_en TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (usuario_id) REFERENCES usuarios(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS rutina_sesiones (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario_id INTEGER NOT NULL,
            dia_semana TEXT NOT NULL,
            hora TEXT NOT NULL,
            deporte TEXT NOT NULL,
            lugar_nombre TEXT NOT NULL,
            direccion TEXT NOT NULL,
            es_evento INTEGER DEFAULT 0,
            duracion_horas REAL DEFAULT 1.0,
            estado TEXT DEFAULT 'pendiente',
            fecha_registro TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (usuario_id) REFERENCES usuarios(id)
        )
    ''')

    cursor.execute('SELECT COUNT(*) AS total FROM deportivos')
    fila_count = cursor.fetchone()
    count = fila_count['total'] if isinstance(fila_count, dict) else fila_count[0]

    if count == 0:
        foto_inicial = "https://lh3.googleusercontent.com/gps-cs-s/ANWiy9S1NEF6UE9cgardN8A8aWvj40rmwJ3kTfHfPT8L4gi1HxFLSFAMFea19mdRgGoH_1YzvStX9qY4VRZ4nsX_eJioWfHLF6NLK7_1pqWL_qTdju4YazIAKm2P6poDOiV8uFB_NhWB=w243-h174-n-k-no-nu"
        cursor.execute('''
            INSERT INTO deportivos (nombre, direccion, servicios, descripcion, foto_url)
            VALUES (?, ?, ?, ?, ?)
        ''', (
            'Complejo deportivo El Tepalcate',
            'Calle Cajetito s/n Nueva Tepalcate 56334',
            'Alberca Semiolimpica de natacion, pista de atletismo, canchas de fronton, futbol, voleibol y basquetbol, gimnasio de box, taekwondo, kick boxing, gimnasia y parque infantil',
            'Es un espacio público para la sana convivencia y la actividad física.',
            foto_inicial
        ))
        dep_id = cursor.lastrowid

        cursor.execute('INSERT INTO fotos_deportivo (deportivo_id, foto_url) VALUES (?, ?)', (dep_id, foto_inicial))
        cursor.execute('''
            INSERT INTO opiniones (deportivo_id, autor, calificacion, comentario)
            VALUES (?, ?, ?, ?)
        ''', (dep_id, 'Roberto Alvarado.', 5, 'Muy pocos lugares como este deportivo, estadio, albercas, frontón, vóleibol, basquetbol, gimnasia... Es perfecto!.'))

    conn.commit()
    conn.close()


def obtener_rol_actual():
    if not current_user.is_authenticated:
        return None
    conn = get_db()
    user = conn.execute('SELECT rol FROM usuarios WHERE id = ?', (current_user.id,)).fetchone()
    conn.close()
    return user['rol'] if user and user['rol'] else 'usuario'


def es_admin_actual():
    return obtener_rol_actual() == 'admin'


def admin_requerido(f):
    @wraps(f)
    def decorada(*args, **kwargs):
        if not current_user.is_authenticated:
            return jsonify({'error': 'Debes iniciar sesión.'}), 401
        if not es_admin_actual():
            return jsonify({'error': 'Acceso restringido: se requiere cuenta de administrador.'}), 403
        return f(*args, **kwargs)
    return decorada


def hacer_administrador(dato_usuario):
    """Convierte a un usuario existente en 'admin' por su email o nombre."""
    if not dato_usuario or not str(dato_usuario).strip():
        return False
    valor = str(dato_usuario).strip()
    conn = get_db()
    cur = conn.execute(
        "UPDATE usuarios SET rol = 'admin' WHERE LOWER(email) = LOWER(?) OR LOWER(nombre) = LOWER(?)",
        (valor, valor)
    )
    conn.commit()
    actualizados = cur.rowcount
    conn.close()
    return actualizados > 0


def guardar_imagen(archivo):
    if not archivo or not archivo.filename:
        return None
    ext = os.path.splitext(archivo.filename)[1].lower()
    if ext not in {'.png', '.jpg', '.jpeg', '.webp', '.gif'}:
        return None
    nombre_archivo = f"{uuid.uuid4().hex}{ext}"
    ruta_guardado = os.path.join(UPLOAD_FOLDER, nombre_archivo)
    archivo.save(ruta_guardado)
    return f"/static/uploads/{nombre_archivo}"


@app.route('/')
@app.route('/index.html')
def index():
    return render_template('index.html')


@app.route('/deportivos.html')
def deportivos_page():
    return render_template('deportivos.html')


@app.route('/formulario.html')
def registro_page():
    return render_template('formulario.html')


@app.route('/deportes.html')
def deportes_page():
    return render_template('deportes.html')


@app.route('/beneficios.html')
def beneficios():
    return render_template('beneficios.html')


@app.route('/comunidad.html')
@app.route('/comunidad')
def pagina_comunidad():
    return render_template('comunidad.html')


@app.route('/rutina.html')
def pagina_rutina():
    return render_template('rutina.html')


@app.route('/api/register', methods=['POST'])
def api_register():
    if request.content_type and 'multipart/form-data' in request.content_type:
        nombre = request.form.get('nombre', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        foto_url = guardar_imagen(request.files.get('foto_perfil')) or AVATAR_DEFAULT
    else:
        data = request.get_json(silent=True) or {}
        nombre = str(data.get('nombre', '')).strip()
        email = str(data.get('email', '')).strip().lower()
        password = str(data.get('password', ''))
        foto_url = AVATAR_DEFAULT

    if not nombre or not email or len(password) < 6:
        return jsonify({'error': 'Completa todos los campos (contraseña de al menos 6 caracteres).'}), 400

    conn = get_db()
    existe = conn.execute('SELECT id FROM usuarios WHERE email = ?', (email,)).fetchone()
    if existe:
        conn.close()
        return jsonify({'error': 'Ese correo ya está registrado.'}), 409

    password_hash = generate_password_hash(password)
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO usuarios (nombre, email, password_hash, foto_perfil)
        VALUES (?, ?, ?, ?)
    ''', (nombre, email, password_hash, foto_url))
    nuevo_id = cursor.lastrowid
    conn.commit()

    row = conn.execute(
        'SELECT id, nombre, email, foto_perfil, creado_en FROM usuarios WHERE id = ?',
        (nuevo_id,)
    ).fetchone()
    conn.close()

    login_user(Usuario(row), remember=True)

    return jsonify({'mensaje': f'¡Cuenta creada! Bienvenido/a, {nombre}.'}), 201


@app.route('/api/login', methods=['POST'])
def api_login():
    data = request.get_json(silent=True) or {}
    email = str(data.get('email', '')).strip().lower()
    password = str(data.get('password', ''))
    remember = bool(data.get('remember', True))

    conn = get_db()
    user_row = conn.execute('SELECT * FROM usuarios WHERE email = ?', (email,)).fetchone()
    conn.close()

    if not user_row or not check_password_hash(user_row['password_hash'], password):
        return jsonify({'error': 'Correo o contraseña incorrectos.'}), 401

    usuario = Usuario(user_row)
    login_user(usuario, remember=remember)

    return jsonify({'mensaje': f"¡Bienvenido/a, {usuario.nombre}!"})


@app.route('/api/sesion', methods=['GET'])
def api_sesion():
    if not current_user.is_authenticated:
        return jsonify({'autenticado': False, 'es_admin': False, 'rol': None})

    rol = obtener_rol_actual()
    return jsonify({
        'autenticado': True,
        'id': current_user.id,
        'nombre': current_user.nombre,
        'email': current_user.email,
        'foto_perfil': current_user.foto_perfil,
        'creado_en': str(current_user.creado_en) if current_user.creado_en else '',
        'rol': rol,
        'es_admin': rol == 'admin'
    })


@app.route('/api/perfil', methods=['POST'])
@login_required
def api_actualizar_perfil():
    nombre = request.form.get('nombre', '').strip()
    nueva_foto = guardar_imagen(request.files.get('foto_perfil'))

    nombre_final = nombre if nombre else current_user.nombre
    foto_final = nueva_foto if nueva_foto else current_user.foto_perfil

    conn = get_db()
    conn.execute(
        'UPDATE usuarios SET nombre = ?, foto_perfil = ? WHERE id = ?',
        (nombre_final, foto_final, current_user.id)
    )
    conn.execute(
        'UPDATE opiniones SET autor = ? WHERE usuario_id = ?',
        (nombre_final, current_user.id)
    )
    conn.commit()
    conn.close()

    return jsonify({
        'mensaje': 'Perfil actualizado correctamente.',
        'nombre': nombre_final,
        'foto_perfil': foto_final
    })


@app.route('/api/logout', methods=['POST'])
@login_required
def api_logout():
    logout_user()
    return jsonify({'mensaje': 'Sesión cerrada.'})


@app.route('/api/deportivos', methods=['GET'])
def listar_deportivos():
    buscar = request.args.get('q', '').strip().lower()

    conn = get_db()
    rows = conn.execute('''
        SELECT d.*, u.nombre AS creador_nombre, u.foto_perfil AS creador_foto
        FROM deportivos d
        LEFT JOIN usuarios u ON d.usuario_id = u.id
        ORDER BY d.id DESC
    ''').fetchall()

    resultado = []
    for row in rows:
        fotos_rows = conn.execute(
            'SELECT foto_url FROM fotos_deportivo WHERE deportivo_id = ? ORDER BY id ASC',
            (row['id'],)
        ).fetchall()
        fotos_list = [f['foto_url'] for f in fotos_rows if f['foto_url']]
        if not fotos_list and row['foto_url']:
            fotos_list = [row['foto_url']]

        opiniones_rows = conn.execute('''
            SELECT o.id, o.autor, o.calificacion, o.comentario, o.creado_en,
                   u.nombre AS usuario_nombre, u.foto_perfil AS usuario_foto
            FROM opiniones o
            LEFT JOIN usuarios u ON o.usuario_id = u.id
            WHERE o.deportivo_id = ?
            ORDER BY o.id DESC
        ''', (row['id'],)).fetchall()

        opiniones_list = []
        for op in opiniones_rows:
            opiniones_list.append({
                'id': op['id'],
                'autor': op['usuario_nombre'] or op['autor'],
                'foto_perfil': op['usuario_foto'] or AVATAR_DEFAULT,
                'calificacion': op['calificacion'],
                'comentario': op['comentario'],
                'creado_en': str(op['creado_en']) if op['creado_en'] else ''
            })

        servicios_list = [s.strip() for s in row['servicios'].split(',') if s.strip()]

        item = {
            'id': row['id'],
            'nombre': row['nombre'],
            'direccion': row['direccion'],
            'servicios': servicios_list,
            'descripcion': row['descripcion'],
            'horarios_info': row['horarios_info'] or '',
            'requisitos_info': row['requisitos_info'] or '',
            'telefono': row['telefono'] or '',
            'foto': fotos_list[0] if fotos_list else '',
            'fotos': fotos_list,
            'opiniones': opiniones_list,
            'usuario_id': row['usuario_id'],
            'creador_nombre': row['creador_nombre'] or 'Comunidad Sport Finder',
            'creador_foto': row['creador_foto'] or AVATAR_DEFAULT
        }

        if buscar:
            texto_buscable = f"{item['nombre']} {item['direccion']} {item['descripcion']} {' '.join(servicios_list)}".lower()
            if buscar not in texto_buscable:
                continue

        resultado.append(item)

    conn.close()
    return jsonify(resultado)


@app.route('/api/deportivos', methods=['POST'])
@login_required
def crear_deportivo():
    nombre = request.form.get('nombre', '').strip()
    direccion = request.form.get('direccion', '').strip()
    servicios = request.form.get('servicios', '').strip()
    descripcion = request.form.get('descripcion', '').strip()
    horarios_info = request.form.get('horarios_info', '').strip()
    requisitos_info = request.form.get('requisitos_info', '').strip()
    telefono = request.form.get('telefono', '').strip()

    if not all([nombre, direccion, servicios, descripcion]):
        return jsonify({'error': 'Todos los campos obligatorios deben llenarse.'}), 400

    archivos = request.files.getlist('fotos')
    if not archivos:
        unica = request.files.get('foto')
        if unica:
            archivos = [unica]

    if len(archivos) > 6:
        return jsonify({'error': 'Puedes subir máximo 6 fotos por deportivo.'}), 400

    urls_guardadas = []
    for archivo in archivos:
        if archivo and archivo.filename:
            url = guardar_imagen(archivo)
            if not url:
                return jsonify({'error': 'Formato de imagen no permitido.'}), 400
            urls_guardadas.append(url)

    foto_principal = urls_guardadas[0] if urls_guardadas else ''

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO deportivos (nombre, direccion, servicios, descripcion, horarios_info, requisitos_info, telefono, foto_url, usuario_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (nombre, direccion, servicios, descripcion, horarios_info, requisitos_info, telefono, foto_principal, current_user.id))
    nuevo_id = cursor.lastrowid

    for url in urls_guardadas:
        cursor.execute('INSERT INTO fotos_deportivo (deportivo_id, foto_url) VALUES (?, ?)', (nuevo_id, url))

    conn.commit()
    conn.close()

    return jsonify({'id': nuevo_id, 'fotos': urls_guardadas, 'mensaje': 'Deportivo registrado correctamente.'}), 201


@app.route('/api/deportivos/<int:deportivo_id>/opiniones', methods=['POST'])
@login_required
def crear_opinion(deportivo_id):
    data = request.get_json(silent=True) or {}
    comentario = str(data.get('comentario', '')).strip()
    try:
        calificacion = int(data.get('calificacion', 5))
    except (ValueError, TypeError):
        calificacion = 5

    if not comentario or not (1 <= calificacion <= 5):
        return jsonify({'error': 'Escribe un comentario válido.'}), 400

    conn = get_db()
    existe = conn.execute('SELECT id FROM deportivos WHERE id = ?', (deportivo_id,)).fetchone()
    if not existe:
        conn.close()
        return jsonify({'error': 'El deportivo no existe.'}), 404

    conn.execute('''
        INSERT INTO opiniones (deportivo_id, usuario_id, autor, calificacion, comentario)
        VALUES (?, ?, ?, ?, ?)
    ''', (deportivo_id, current_user.id, current_user.nombre, calificacion, comentario))
    conn.commit()
    conn.close()

    return jsonify({'mensaje': 'Reseña guardada.'}), 201


@app.route('/api/eventos', methods=['GET'])
def listar_eventos():
    conn = get_db()
    rows = conn.execute('''
        SELECT e.*, u.nombre AS creador_nombre, u.foto_perfil AS creador_foto
        FROM eventos e
        LEFT JOIN usuarios u ON e.usuario_id = u.id
        ORDER BY e.fecha_evento ASC
    ''').fetchall()
    conn.close()

    ahora = datetime.now()
    eventos = []

    for row in rows:
        expirado = False
        try:
            fecha_dt = datetime.fromisoformat(str(row['fecha_evento']))
            if fecha_dt < ahora:
                expirado = True
        except Exception:
            pass

        eventos.append({
            'id': row['id'],
            'titulo': row['titulo'],
            'tipo': row['tipo'],
            'lugar': row['lugar'],
            'fecha_evento': str(row['fecha_evento']),
            'recompensa': row['recompensa'] or '',
            'descripcion': row['descripcion'],
            'foto': row['foto_url'] or '',
            'expirado': expirado,
            'creador_nombre': row['creador_nombre'] or 'Comunidad Sport Finder',
            'creador_foto': row['creador_foto'] or AVATAR_DEFAULT
        })

    return jsonify(eventos)


@app.route('/api/deportivos/<int:deportivo_id>', methods=['DELETE'])
def eliminar_deportivo(deportivo_id):
    if not current_user.is_authenticated:
        return jsonify({'error': 'Debes iniciar sesión para eliminar un deportivo.'}), 401

    conn = get_db()
    dep = conn.execute('SELECT id, usuario_id FROM deportivos WHERE id = ?', (deportivo_id,)).fetchone()
    if not dep:
        conn.close()
        return jsonify({'error': 'El deportivo no existe.'}), 404

    es_dueno = dep['usuario_id'] is not None and dep['usuario_id'] == current_user.id
    if not (es_admin_actual() or es_dueno):
        conn.close()
        return jsonify({'error': 'Solo un administrador o quien registró este deportivo puede eliminarlo.'}), 403

    conn.execute('DELETE FROM fotos_deportivo WHERE deportivo_id = ?', (deportivo_id,))
    conn.execute('DELETE FROM opiniones WHERE deportivo_id = ?', (deportivo_id,))
    conn.execute('DELETE FROM deportivos WHERE id = ?', (deportivo_id,))
    conn.commit()
    conn.close()

    return jsonify({'mensaje': 'Deportivo eliminado correctamente.'})


@app.route('/api/deportivos/<int:deportivo_id>', methods=['PUT', 'POST'])
@login_required
@admin_requerido
def admin_editar_deportivo(deportivo_id):
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('SELECT * FROM deportivos WHERE id = ?', (deportivo_id,))
    actual = cursor.fetchone()
    if not actual:
        conn.close()
        return jsonify({'error': 'Deportivo no encontrado.'}), 404

    es_json = request.is_json
    data = request.get_json(silent=True) if es_json else request.form

    nombre = str(data.get('nombre', actual['nombre'])).strip() or actual['nombre']
    direccion = str(data.get('direccion', actual['direccion'])).strip() or actual['direccion']
    servicios = str(data.get('servicios', actual['servicios'])).strip() or actual['servicios']
    descripcion = str(data.get('descripcion', actual['descripcion'])).strip() or actual['descripcion']
    horarios_info = str(data.get('horarios_info', actual['horarios_info'] or '')).strip()
    requisitos_info = str(data.get('requisitos_info', actual['requisitos_info'] or '')).strip()
    telefono = str(data.get('telefono', actual['telefono'] or '')).strip()

    nuevas_urls = []

    if not es_json:
        archivos = request.files.getlist('fotos')
        if not archivos and request.files.get('foto'):
            archivos = [request.files.get('foto')]

        for archivo in archivos:
            if archivo and archivo.filename:
                url = guardar_imagen(archivo)
                if not url:
                    conn.close()
                    return jsonify({'error': 'Formato de imagen no permitido.'}), 400
                nuevas_urls.append(url)

    cursor.execute(
        'SELECT foto_url FROM fotos_deportivo WHERE deportivo_id = ? ORDER BY id ASC',
        (deportivo_id,)
    )
    fotos_previas = [f['foto_url'] for f in cursor.fetchall() if f['foto_url']]
    if not fotos_previas and actual['foto_url']:
        fotos_previas = [actual['foto_url']]

    for url in nuevas_urls:
        cursor.execute(
            'INSERT INTO fotos_deportivo (deportivo_id, foto_url) VALUES (?, ?)',
            (deportivo_id, url)
        )
        if url not in fotos_previas:
            fotos_previas.append(url)

    foto_principal = fotos_previas[0] if fotos_previas else (actual['foto_url'] or '')

    cursor.execute('''
        UPDATE deportivos
        SET nombre = ?, direccion = ?, servicios = ?, descripcion = ?,
            horarios_info = ?, requisitos_info = ?, telefono = ?, foto_url = ?
        WHERE id = ?
    ''', (
        nombre, direccion, servicios, descripcion,
        horarios_info, requisitos_info, telefono, foto_principal, deportivo_id
    ))

    conn.commit()
    conn.close()

    return jsonify({
        'mensaje': 'Deportivo actualizado y fotos agregadas correctamente.',
        'fotos': fotos_previas
    })


@app.route('/api/admin/usuarios', methods=['GET'])
@login_required
@admin_requerido
def admin_ver_usuarios():
    busqueda = str(request.args.get('q', '')).strip().lower()
    conn = get_db()
    cursor = conn.cursor()

    if busqueda:
        patron = f"%{busqueda}%"
        cursor.execute('''
            SELECT id, nombre, email, foto_perfil, rol, creado_en
            FROM usuarios
            WHERE LOWER(nombre) LIKE ? OR LOWER(email) LIKE ?
            ORDER BY id DESC
        ''', (patron, patron))
    else:
        cursor.execute('''
            SELECT id, nombre, email, foto_perfil, rol, creado_en
            FROM usuarios
            ORDER BY id DESC
        ''')

    filas = cursor.fetchall()
    conn.close()

    usuarios = [
        {
            'id': f['id'],
            'nombre': f['nombre'],
            'email': f['email'],
            'foto_perfil': f['foto_perfil'] or AVATAR_DEFAULT,
            'rol': f['rol'] or 'usuario',
            'creado_en': str(f['creado_en']) if f['creado_en'] else ''
        }
        for f in filas
    ]

    return jsonify({
        'total': len(usuarios),
        'usuarios': usuarios
    })


@app.route('/api/eventos', methods=['POST'])
@login_required
def crear_evento():
    titulo = request.form.get('titulo', '').strip()
    tipo = request.form.get('tipo', '').strip()
    lugar = request.form.get('lugar', '').strip()
    fecha_evento = request.form.get('fecha_evento', '').strip()
    recompensa = request.form.get('recompensa', '').strip()
    descripcion = request.form.get('descripcion', '').strip()

    if not all([titulo, tipo, lugar, fecha_evento, descripcion]):
        return jsonify({'error': 'Completa todos los campos obligatorios.'}), 400

    if tipo not in ('Torneo', 'Competencia', 'Juntada'):
        return jsonify({'error': 'Tipo de evento no válido.'}), 400

    archivo = request.files.get('foto')
    foto_url = ''
    if archivo and archivo.filename:
        url_guardada = guardar_imagen(archivo)
        if not url_guardada:
            return jsonify({'error': 'Formato de imagen no permitido.'}), 400
        foto_url = url_guardada

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO eventos (titulo, tipo, lugar, fecha_evento, recompensa, descripcion, foto_url, usuario_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (titulo, tipo, lugar, fecha_evento, recompensa, descripcion, foto_url, current_user.id))
    conn.commit()
    conn.close()

    return jsonify({'mensaje': 'Evento publicado correctamente.'}), 201


@app.route('/api/rutina', methods=['GET'])
def obtener_rutina():
    if not current_user.is_authenticated:
        return jsonify({'autenticado': False, 'sesiones': [], 'horas_mes': 0})

    conn = get_db()
    config = conn.execute(
        'SELECT * FROM rutinas_usuario WHERE usuario_id = ?',
        (current_user.id,)
    ).fetchone()

    sesiones = conn.execute(
        'SELECT * FROM rutina_sesiones WHERE usuario_id = ? ORDER BY id ASC',
        (current_user.id,)
    ).fetchall()

    sesiones_cumplidas = conn.execute('''
        SELECT duracion_horas, fecha_registro
        FROM rutina_sesiones
        WHERE usuario_id = ? AND estado = 'cumplido'
    ''', (current_user.id,)).fetchall()
    conn.close()

    mes_actual = datetime.now().strftime('%Y-%m')
    horas_mes = 0.0
    for s in sesiones_cumplidas:
        fecha_str = str(s['fecha_registro'] or '')
        if fecha_str.startswith(mes_actual):
            horas_mes += float(s['duracion_horas'] or 0)

    return jsonify({
        'autenticado': True,
        'config': dict(config) if config else None,
        'sesiones': [dict(s) for s in sesiones],
        'horas_mes': round(horas_mes, 1)
    })


@app.route('/api/rutina/generar', methods=['POST'])
@login_required
def generar_rutina():
    data = request.get_json(silent=True) or {}
    objetivo = str(data.get('objetivo', 'Mantenerme activo')).strip()
    dias = data.get('dias', ['Lunes', 'Miércoles', 'Viernes'])
    horario = str(data.get('horario', '18:00')).strip()
    cercania = float(data.get('cercania', 5))
    deportes = [d.strip() for d in data.get('deportes', []) if d.strip()]
    canal = str(data.get('canal_recordatorio', 'notificacion')).strip()
    acompanante = str(data.get('telefono_acompanante', '')).strip()

    if not dias:
        return jsonify({'error': 'Selecciona al menos un día disponible.'}), 400

    conn = get_db()
    deportivos = conn.execute('SELECT * FROM deportivos').fetchall()
    eventos = conn.execute('SELECT * FROM eventos').fetchall()
    candidatos = []
    for d in deportivos:
        texto = f"{d['nombre']} {d['servicios']} {d['descripcion']}".lower()
        if not deportes or any(dep.lower() in texto for dep in deportes):
            candidatos.append({
                'lugar_nombre': d['nombre'],
                'direccion': d['direccion'],
                'es_evento': 0
            })

    if not candidatos:
        candidatos = [
            {'lugar_nombre': d['nombre'], 'direccion': d['direccion'], 'es_evento': 0}
            for d in deportivos
        ]

    for ev in eventos:
        candidatos.append({
            'lugar_nombre': f"Evento: {ev['titulo']}",
            'direccion': ev['lugar'],
            'es_evento': 1
        })

    if not candidatos:
        conn.close()
        return jsonify({'error': 'Aún no hay deportivos o eventos registrados.'}), 400

    conn.execute('''
        INSERT INTO rutinas_usuario (usuario_id, objetivo, dias_disponibles, horario, cercania_km, deportes, canal_recordatorio, telefono_acompanante)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(usuario_id) DO UPDATE SET
            objetivo = excluded.objetivo,
            dias_disponibles = excluded.dias_disponibles,
            horario = excluded.horario,
            cercania_km = excluded.cercania_km,
            deportes = excluded.deportes,
            canal_recordatorio = excluded.canal_recordatorio,
            telefono_acompanante = excluded.telefono_acompanante,
            actualizado_en = CURRENT_TIMESTAMP
    ''', (
        current_user.id,
        objetivo,
        ','.join(dias),
        horario,
        cercania,
        ','.join(deportes) if deportes else 'Actividad general',
        canal,
        acompanante
    ))
    conn.execute('DELETE FROM rutina_sesiones WHERE usuario_id = ?', (current_user.id,))

    lista_deportes = deportes if deportes else ['Entrenamiento funcional']
    for i, dia in enumerate(dias):
        lugar = candidatos[i % len(candidatos)]
        deporte_dia = lista_deportes[i % len(lista_deportes)]
        conn.execute('''
            INSERT INTO rutina_sesiones (usuario_id, dia_semana, hora, deporte, lugar_nombre, direccion, es_evento, duracion_horas, estado)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pendiente')
        ''', (
            current_user.id,
            dia,
            horario,
            deporte_dia,
            lugar['lugar_nombre'],
            lugar['direccion'],
            lugar['es_evento'],
            1.0
        ))

    conn.commit()
    conn.close()
    return jsonify({'mensaje': 'Rutina semanal generada con lugares reales.'})


@app.route('/api/rutina/sesion/<int:sesion_id>', methods=['PATCH'])
@login_required
def actualizar_estado_sesion(sesion_id):
    data = request.get_json(silent=True) or {}
    nuevo_estado = data.get('estado')
    if nuevo_estado not in ('cumplido', 'faltado', 'pendiente'):
        return jsonify({'error': 'Estado no válido.'}), 400

    conn = get_db()
    sesion = conn.execute(
        'SELECT * FROM rutina_sesiones WHERE id = ? AND usuario_id = ?',
        (sesion_id, current_user.id)
    ).fetchone()

    if not sesion:
        conn.close()
        return jsonify({'error': 'Sesión no encontrada.'}), 404

    conn.execute(
        'UPDATE rutina_sesiones SET estado = ?, fecha_registro = CURRENT_TIMESTAMP WHERE id = ?',
        (nuevo_estado, sesion_id)
    )

    sugerencia = None
    if nuevo_estado == 'faltado':
        alt = conn.execute(
            'SELECT nombre, direccion FROM deportivos WHERE nombre != ? LIMIT 1',
            (sesion['lugar_nombre'],)
        ).fetchone()
        lugar_alt = f"{alt['nombre']} ({alt['direccion']})" if alt else "un parque o espacio cercano a tu casa"
        sugerencia = f"Sin presión: retoma con 25 min de caminata rápida o movilidad ligera en {lugar_alt}."

    conn.commit()
    conn.close()
    return jsonify({'mensaje': 'Avance actualizado.', 'sugerencia': sugerencia})


init_db()

if __name__ == '__main__':
    app.run(debug=True)