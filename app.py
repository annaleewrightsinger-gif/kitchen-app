import os
import json
import base64
from datetime import datetime
from flask import Flask, render_template, request, jsonify
import psycopg2
import psycopg2.extras
import anthropic

app = Flask(__name__)

DATABASE_URL = os.environ.get('DATABASE_URL', '')


def get_db():
    conn = psycopg2.connect(DATABASE_URL, cursor_factory=psycopg2.extras.RealDictCursor)
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.execute('''
        CREATE TABLE IF NOT EXISTS inventory_sections (
            id SERIAL PRIMARY KEY,
            name TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS inventory_items (
            id SERIAL PRIMARY KEY,
            section_id INTEGER,
            name TEXT NOT NULL,
            in_stock INTEGER DEFAULT 1,
            FOREIGN KEY (section_id) REFERENCES inventory_sections(id)
        );
        CREATE TABLE IF NOT EXISTS meals (
            id SERIAL PRIMARY KEY,
            name TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS meal_ingredients (
            id SERIAL PRIMARY KEY,
            meal_id INTEGER,
            name TEXT NOT NULL,
            FOREIGN KEY (meal_id) REFERENCES meals(id)
        );
        CREATE TABLE IF NOT EXISTS shopping_extras (
            id SERIAL PRIMARY KEY,
            name TEXT NOT NULL,
            checked INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS receipts (
            id SERIAL PRIMARY KEY,
            date TEXT NOT NULL,
            total REAL DEFAULT 0,
            store_name TEXT,
            raw_text TEXT
        );
        CREATE TABLE IF NOT EXISTS receipt_items (
            id SERIAL PRIMARY KEY,
            receipt_id INTEGER,
            name TEXT NOT NULL,
            price REAL DEFAULT 0,
            FOREIGN KEY (receipt_id) REFERENCES receipts(id)
        );
    ''')
    conn.commit()
    cur.close()
    conn.close()


try:
    init_db()
except Exception as e:
    print(f"DB init error (will retry on first request): {e}")


def ingredient_status(cur, name):
    cur.execute('SELECT in_stock FROM inventory_items WHERE LOWER(name)=LOWER(%s)', (name,))
    row = cur.fetchone()
    if row is None:
        return 'unknown'
    return 'in_stock' if row['in_stock'] else 'out_of_stock'


# ── Inventory ──────────────────────────────────────────────────────────────

@app.route('/api/inventory/sections', methods=['GET'])
def get_sections():
    conn = get_db()
    cur = conn.cursor()
    cur.execute('SELECT * FROM inventory_sections ORDER BY name')
    sections = cur.fetchall()
    result = []
    for s in sections:
        cur.execute('SELECT * FROM inventory_items WHERE section_id=%s ORDER BY name', (s['id'],))
        items = cur.fetchall()
        result.append({'id': s['id'], 'name': s['name'], 'items': [dict(i) for i in items]})
    cur.close()
    conn.close()
    return jsonify(result)


@app.route('/api/inventory/sections', methods=['POST'])
def add_section():
    data = request.json
    conn = get_db()
    cur = conn.cursor()
    cur.execute('INSERT INTO inventory_sections (name) VALUES (%s) RETURNING id', (data['name'],))
    section_id = cur.fetchone()['id']
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({'id': section_id, 'name': data['name'], 'items': []})


@app.route('/api/inventory/sections/<int:section_id>', methods=['DELETE'])
def delete_section(section_id):
    conn = get_db()
    cur = conn.cursor()
    cur.execute('DELETE FROM inventory_items WHERE section_id=%s', (section_id,))
    cur.execute('DELETE FROM inventory_sections WHERE id=%s', (section_id,))
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({'ok': True})


@app.route('/api/inventory/sections/<int:section_id>/rename', methods=['POST'])
def rename_section(section_id):
    data = request.json
    conn = get_db()
    cur = conn.cursor()
    cur.execute('UPDATE inventory_sections SET name=%s WHERE id=%s', (data['name'], section_id))
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({'ok': True})


@app.route('/api/inventory/items', methods=['POST'])
def add_item():
    data = request.json
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        'INSERT INTO inventory_items (section_id, name, in_stock) VALUES (%s,%s,%s) RETURNING id',
        (data['section_id'], data['name'], data.get('in_stock', 1))
    )
    item_id = cur.fetchone()['id']
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({'id': item_id, 'section_id': data['section_id'],
                    'name': data['name'], 'in_stock': data.get('in_stock', 1)})


@app.route('/api/inventory/items/<int:item_id>', methods=['DELETE'])
def delete_item(item_id):
    conn = get_db()
    cur = conn.cursor()
    cur.execute('DELETE FROM inventory_items WHERE id=%s', (item_id,))
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({'ok': True})


@app.route('/api/inventory/items/<int:item_id>/toggle', methods=['POST'])
def toggle_item(item_id):
    conn = get_db()
    cur = conn.cursor()
    cur.execute('SELECT in_stock FROM inventory_items WHERE id=%s', (item_id,))
    item = cur.fetchone()
    new_status = 0 if item['in_stock'] else 1
    cur.execute('UPDATE inventory_items SET in_stock=%s WHERE id=%s', (new_status, item_id))
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({'in_stock': new_status})


# ── Meals ──────────────────────────────────────────────────────────────────

@app.route('/api/meals', methods=['GET'])
def get_meals():
    conn = get_db()
    cur = conn.cursor()
    cur.execute('SELECT * FROM meals ORDER BY name')
    meals = cur.fetchall()
    result = []
    for m in meals:
        cur.execute('SELECT * FROM meal_ingredients WHERE meal_id=%s', (m['id'],))
        ings = cur.fetchall()
        ing_list = [{'id': i['id'], 'name': i['name'],
                     'status': ingredient_status(cur, i['name'])} for i in ings]
        result.append({'id': m['id'], 'name': m['name'], 'ingredients': ing_list})
    cur.close()
    conn.close()
    return jsonify(result)


@app.route('/api/meals', methods=['POST'])
def add_meal():
    data = request.json
    conn = get_db()
    cur = conn.cursor()
    cur.execute('INSERT INTO meals (name) VALUES (%s) RETURNING id', (data['name'],))
    meal_id = cur.fetchone()['id']
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({'id': meal_id, 'name': data['name'], 'ingredients': []})


@app.route('/api/meals/<int:meal_id>', methods=['DELETE'])
def delete_meal(meal_id):
    conn = get_db()
    cur = conn.cursor()
    cur.execute('DELETE FROM meal_ingredients WHERE meal_id=%s', (meal_id,))
    cur.execute('DELETE FROM meals WHERE id=%s', (meal_id,))
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({'ok': True})


@app.route('/api/meals/<int:meal_id>/ingredients', methods=['POST'])
def add_ingredient(meal_id):
    data = request.json
    conn = get_db()
    cur = conn.cursor()
    cur.execute('INSERT INTO meal_ingredients (meal_id, name) VALUES (%s,%s) RETURNING id',
                (meal_id, data['name']))
    ing_id = cur.fetchone()['id']
    status = ingredient_status(cur, data['name'])
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({'id': ing_id, 'name': data['name'], 'status': status})


@app.route('/api/meals/ingredients/<int:ing_id>', methods=['DELETE'])
def delete_ingredient(ing_id):
    conn = get_db()
    cur = conn.cursor()
    cur.execute('DELETE FROM meal_ingredients WHERE id=%s', (ing_id,))
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({'ok': True})


# ── Shopping ───────────────────────────────────────────────────────────────

@app.route('/api/shopping', methods=['GET'])
def get_shopping():
    conn = get_db()
    cur = conn.cursor()
    cur.execute('''
        SELECT DISTINCT mi.name
        FROM meal_ingredients mi
        JOIN inventory_items ii ON LOWER(mi.name) = LOWER(ii.name)
        WHERE ii.in_stock = 0
        ORDER BY mi.name
    ''')
    auto_rows = cur.fetchall()
    cur.execute('SELECT * FROM shopping_extras ORDER BY id')
    extras = cur.fetchall()
    cur.close()
    conn.close()
    return jsonify({'auto': [r['name'] for r in auto_rows],
                    'extras': [dict(e) for e in extras]})


@app.route('/api/shopping/extras', methods=['POST'])
def add_extra():
    data = request.json
    conn = get_db()
    cur = conn.cursor()
    cur.execute('INSERT INTO shopping_extras (name) VALUES (%s) RETURNING id', (data['name'],))
    extra_id = cur.fetchone()['id']
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({'id': extra_id, 'name': data['name'], 'checked': 0})


@app.route('/api/shopping/extras/<int:extra_id>', methods=['DELETE'])
def delete_extra(extra_id):
    conn = get_db()
    cur = conn.cursor()
    cur.execute('DELETE FROM shopping_extras WHERE id=%s', (extra_id,))
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({'ok': True})


@app.route('/api/shopping/extras/<int:extra_id>/toggle', methods=['POST'])
def toggle_extra(extra_id):
    conn = get_db()
    cur = conn.cursor()
    cur.execute('SELECT checked FROM shopping_extras WHERE id=%s', (extra_id,))
    extra = cur.fetchone()
    new_status = 0 if extra['checked'] else 1
    cur.execute('UPDATE shopping_extras SET checked=%s WHERE id=%s', (new_status, extra_id))
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({'checked': new_status})


# ── Receipts ───────────────────────────────────────────────────────────────

@app.route('/api/receipts', methods=['GET'])
def get_receipts():
    conn = get_db()
    cur = conn.cursor()
    cur.execute('SELECT * FROM receipts ORDER BY date DESC')
    receipts = cur.fetchall()
    result = []
    for r in receipts:
        cur.execute('SELECT * FROM receipt_items WHERE receipt_id=%s', (r['id'],))
        items = cur.fetchall()
        result.append({**dict(r), 'items': [dict(i) for i in items]})
    cur.close()
    conn.close()
    return jsonify(result)


@app.route('/api/receipts/scan', methods=['POST'])
def scan_receipt():
    if 'image' not in request.files:
        return jsonify({'error': 'No image provided'}), 400

    file = request.files['image']
    img_data = base64.standard_b64encode(file.read()).decode('utf-8')
    media_type = file.content_type or 'image/jpeg'

    client = anthropic.Anthropic()
    response = client.messages.create(
        model='claude-opus-4-8',
        max_tokens=2000,
        messages=[{
            'role': 'user',
            'content': [
                {'type': 'image',
                 'source': {'type': 'base64', 'media_type': media_type, 'data': img_data}},
                {'type': 'text', 'text': (
                    'Extract all items and prices from this grocery receipt. '
                    'Also identify the store name and total amount paid.\n'
                    'Return ONLY a JSON object with this exact structure:\n'
                    '{"store_name": "Store Name or null", "total": 0.00, '
                    '"items": [{"name": "Item Name", "price": 0.00}]}'
                )}
            ]
        }]
    )

    try:
        text = response.content[0].text.strip()
        if text.startswith('```'):
            text = text.split('```')[1]
            if text.startswith('json'):
                text = text[4:]
        parsed = json.loads(text.strip())
    except Exception:
        return jsonify({'error': 'Could not parse receipt — try a clearer photo'}), 500

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        'INSERT INTO receipts (date, total, store_name, raw_text) VALUES (%s,%s,%s,%s) RETURNING id',
        (datetime.now().strftime('%Y-%m-%d'), parsed.get('total', 0),
         parsed.get('store_name'), response.content[0].text)
    )
    receipt_id = cur.fetchone()['id']

    updated = []
    for item in parsed.get('items', []):
        cur.execute('INSERT INTO receipt_items (receipt_id, name, price) VALUES (%s,%s,%s)',
                    (receipt_id, item['name'], item.get('price', 0)))
        cur.execute(
            'UPDATE inventory_items SET in_stock=1 WHERE LOWER(name)=LOWER(%s)', (item['name'],)
        )
        if cur.rowcount:
            updated.append(item['name'])

    conn.commit()
    cur.execute('SELECT * FROM receipt_items WHERE receipt_id=%s', (receipt_id,))
    items_result = cur.fetchall()
    cur.close()
    conn.close()

    return jsonify({
        'id': receipt_id,
        'store_name': parsed.get('store_name'),
        'total': parsed.get('total', 0),
        'date': datetime.now().strftime('%Y-%m-%d'),
        'items': [dict(i) for i in items_result],
        'inventory_updated': updated
    })


@app.route('/api/receipts/stats', methods=['GET'])
def receipt_stats():
    conn = get_db()
    cur = conn.cursor()
    cur.execute('SELECT SUM(total) as t FROM receipts')
    total = cur.fetchone()['t'] or 0
    cur.execute(
        'SELECT store_name, SUM(total) as total, COUNT(*) as trips '
        'FROM receipts GROUP BY store_name ORDER BY total DESC'
    )
    by_store = cur.fetchall()
    cur.execute(
        'SELECT name, SUM(price) as total, COUNT(*) as count '
        'FROM receipt_items GROUP BY LOWER(name) ORDER BY total DESC LIMIT 10'
    )
    top_items = cur.fetchall()
    cur.close()
    conn.close()
    return jsonify({
        'total_spent': float(total),
        'by_store': [dict(r) for r in by_store],
        'top_items': [dict(r) for r in top_items]
    })


@app.route('/api/receipts/<int:receipt_id>', methods=['DELETE'])
def delete_receipt(receipt_id):
    conn = get_db()
    cur = conn.cursor()
    cur.execute('DELETE FROM receipt_items WHERE receipt_id=%s', (receipt_id,))
    cur.execute('DELETE FROM receipts WHERE id=%s', (receipt_id,))
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({'ok': True})


# ── Recipe scan ────────────────────────────────────────────────────────────

@app.route('/api/recipes/scan', methods=['POST'])
def scan_recipe():
    if 'image' not in request.files:
        return jsonify({'error': 'No image'}), 400

    file = request.files['image']
    img_data = base64.standard_b64encode(file.read()).decode('utf-8')
    media_type = file.content_type or 'image/jpeg'

    client = anthropic.Anthropic()
    response = client.messages.create(
        model='claude-opus-4-8',
        max_tokens=1500,
        messages=[{
            'role': 'user',
            'content': [
                {'type': 'image',
                 'source': {'type': 'base64', 'media_type': media_type, 'data': img_data}},
                {'type': 'text', 'text': (
                    'Extract the recipe name and ingredients from this image. '
                    'List only ingredient names, no quantities or units.\n'
                    'Return ONLY a JSON object:\n'
                    '{"meal_name": "Recipe Name", "ingredients": ["ingredient1", "ingredient2"]}'
                )}
            ]
        }]
    )

    try:
        text = response.content[0].text.strip()
        if text.startswith('```'):
            text = text.split('```')[1]
            if text.startswith('json'):
                text = text[4:]
        parsed = json.loads(text.strip())
    except Exception:
        return jsonify({'error': 'Could not parse recipe — try a clearer photo'}), 500

    conn = get_db()
    cur = conn.cursor()
    cur.execute('INSERT INTO meals (name) VALUES (%s) RETURNING id', (parsed['meal_name'],))
    meal_id = cur.fetchone()['id']

    ingredients = []
    for name in parsed.get('ingredients', []):
        cur.execute('INSERT INTO meal_ingredients (meal_id, name) VALUES (%s,%s)', (meal_id, name))
        status = ingredient_status(cur, name)
        ingredients.append({'name': name, 'status': status})

    conn.commit()
    cur.close()
    conn.close()
    return jsonify({'id': meal_id, 'name': parsed['meal_name'], 'ingredients': ingredients})


@app.route('/')
def index():
    return render_template('index.html')


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5050))
    app.run(host='0.0.0.0', port=port)
