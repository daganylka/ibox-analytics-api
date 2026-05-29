from flask import Flask, jsonify, request
from flask_cors import CORS
import gspread
from oauth2client.service_account import ServiceAccountCredentials
import os
import json
from datetime import datetime

app = Flask(__name__)
CORS(app)

# ========== КОНФИГУРАЦИЯ ==========
# ID вашей таблицы (не название, а ID из URL)
# Ваш ID из SS_ID: 1p2bd-37CERxiFjAHL7M1J2AJCz7Vz1pkjJmWTNLm4Z0
SPREADSHEET_ID = '1p2bd-37CERxiFjAHL7M1J2AJCz7Vz1pkjJmWTNLm4Z0'

# Названия листов (они могут оставаться по названию)
WORKSHEETS = {
    'sop_tot': 'SOP_месяц_тотал',
    'sop_sku': 'SOP_месяц',
    'sop_array': 'SOP_месяц_массив',
    'history_2026': 'Историчность_2026',
    'history_2025': 'Историчность_2025',
    'mp': 'Маркетплейс_2026',
    'ret': 'Розница_2026'
}

# ========== ПОДКЛЮЧЕНИЕ К GOOGLE SHEETS ==========

def get_google_client():
    """Подключение к Google Sheets через сервисный аккаунт"""
    try:
        creds_json = os.environ.get('GOOGLE_CREDS')
        if not creds_json:
            raise Exception("Переменная окружения GOOGLE_CREDS не найдена")
        
        creds_dict = json.loads(creds_json)
        scope = [
            'https://spreadsheets.google.com/feeds',
            'https://www.googleapis.com/auth/drive.readonly'
        ]
        creds = ServiceAccountCredentials.from_json_keyfile_dict(creds_dict, scope)
        client = gspread.authorize(creds)
        return client
    except Exception as e:
        print(f"Ошибка подключения: {e}")
        return None

def get_worksheet(worksheet_name):
    """Получить лист по ID таблицы и имени листа"""
    client = get_google_client()
    if not client:
        return None
    try:
        # Открываем по ID, а не по названию
        sheet = client.open_by_key(SPREADSHEET_ID)
        worksheet = sheet.worksheet(worksheet_name)
        return worksheet
    except Exception as e:
        print(f"Ошибка открытия листа '{worksheet_name}': {e}")
        return None

def get_all_data(worksheet):
    """Получить все данные с листа в виде списка словарей"""
    if not worksheet:
        return []
    try:
        records = worksheet.get_all_records()
        return records
    except Exception as e:
        print(f"Ошибка чтения данных: {e}")
        return []

# ========== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ==========

def safe_float(value, default=0):
    """Безопасное преобразование в float"""
    try:
        if value is None or value == '':
            return default
        return float(value)
    except (ValueError, TypeError):
        return default

def safe_str(value, default=''):
    """Безопасное преобразование в строку"""
    if value is None:
        return default
    return str(value)

# ========== API ENDPOINTS ==========

@app.route('/', methods=['GET'])
def home():
    """Проверка работоспособности API"""
    return jsonify({
        'ok': True,
        'message': 'iBox Analytics API работает',
        'spreadsheet_id': SPREADSHEET_ID,
        'time': datetime.now().isoformat()
    })

@app.route('/api/sop', methods=['GET'])
def get_sop():
    """Получить данные из SOP_месяц_тотал"""
    worksheet = get_worksheet(WORKSHEETS['sop_tot'])
    data = get_all_data(worksheet)
    
    if not data:
        return jsonify({'ok': False, 'error': 'Не удалось загрузить данные'})
    
    return jsonify({'ok': True, 'data': data, 'count': len(data)})

@app.route('/api/sku', methods=['GET'])
def get_sku():
    """Получить данные из SOP_месяц с фильтрацией"""
    worksheet = get_worksheet(WORKSHEETS['sop_sku'])
    data = get_all_data(worksheet)
    
    if not data:
        return jsonify({'ok': False, 'error': 'Не удалось загрузить данные'})
    
    # Фильтрация по параметрам
    status = request.args.get('status')
    abc = request.args.get('abc')
    xyz = request.args.get('xyz')
    category = request.args.get('category')
    search = request.args.get('search')
    
    if status:
        data = [r for r in data if safe_str(r.get('Статус')) == status]
    if abc:
        data = [r for r in data if safe_str(r.get('ABC')) == abc]
    if xyz:
        data = [r for r in data if safe_str(r.get('XYZ')) == xyz]
    if category:
        data = [r for r in data if safe_str(r.get('Категория')) == category]
    if search:
        search_lower = search.lower()
        data = [r for r in data if search_lower in safe_str(r.get('Артикул')).lower() 
                or search_lower in safe_str(r.get('Номенклатура')).lower()]
    
    return jsonify({'ok': True, 'data': data, 'count': len(data)})

@app.route('/api/sku-grouped', methods=['GET'])
def get_sku_grouped():
    """Получить данные из SOP_месяц с группировкой по SKU"""
    worksheet = get_worksheet(WORKSHEETS['sop_sku'])
    data = get_all_data(worksheet)
    
    if not data:
        return jsonify({'ok': False, 'error': 'Не удалось загрузить данные'})
    
    # Группировка по SKU
    sku_map = {}
    
    for row in data:
        sku = safe_str(row.get('Артикул'))
        if not sku:
            continue
        
        if sku not in sku_map:
            sku_map[sku] = {
                'sku': sku,
                'name': safe_str(row.get('Номенклатура')),
                'cat': safe_str(row.get('Категория')),
                'status': safe_str(row.get('Статус')),
                'abc': safe_str(row.get('ABC')),
                'xyz': safe_str(row.get('XYZ')),
                'total': {
                    'planRev': 0, 'planQty': 0, 'factRev': 0, 'factQty': 0,
                    'smo26m': 0, 'smo26p': 0, 'smo25m': 0, 'smo25p': 0,
                    'tzRF': 0, 'tzTotal': 0
                },
                'channels': {}
            }
        
        channel = safe_str(row.get('Канал'))
        plan_rev = safe_float(row.get('Согласованный план (Выручка)'))
        plan_qty = safe_float(row.get('Согласованный план (Шт.)'))
        fact_rev = safe_float(row.get('Факт Продаж (Выручка)'))
        fact_qty = safe_float(row.get('Факт Продаж (Шт.)'))
        
        # Обновляем тоталы
        sku_map[sku]['total']['planRev'] += plan_rev
        sku_map[sku]['total']['planQty'] += plan_qty
        sku_map[sku]['total']['factRev'] += fact_rev
        sku_map[sku]['total']['factQty'] += fact_qty
        sku_map[sku]['total']['smo26m'] += safe_float(row.get('СМО_2026_-3 мес'))
        sku_map[sku]['total']['smo26p'] += safe_float(row.get('СМО_2026_+3 мес'))
        sku_map[sku]['total']['smo25m'] += safe_float(row.get('СМО_2025_-3 мес'))
        sku_map[sku]['total']['smo25p'] += safe_float(row.get('СМО_2025_+3 мес'))
        sku_map[sku]['total']['tzRF'] += safe_float(row.get('ТЗ РФ (НТЗ)'))
        sku_map[sku]['total']['tzTotal'] += safe_float(row.get('ТЗ тотал (НОС)'))
        
        # Обновляем данные по каналу
        if channel not in sku_map[sku]['channels']:
            sku_map[sku]['channels'][channel] = {
                'channel': channel,
                'planRev': 0, 'planQty': 0, 'factRev': 0, 'factQty': 0,
                'smo26m': 0, 'smo26p': 0
            }
        
        sku_map[sku]['channels'][channel]['planRev'] += plan_rev
        sku_map[sku]['channels'][channel]['planQty'] += plan_qty
        sku_map[sku]['channels'][channel]['factRev'] += fact_rev
        sku_map[sku]['channels'][channel]['factQty'] += fact_qty
        sku_map[sku]['channels'][channel]['smo26m'] += safe_float(row.get('СМО_2026_-3 мес'))
        sku_map[sku]['channels'][channel]['smo26p'] += safe_float(row.get('СМО_2026_+3 мес'))
    
    # Добавляем отклонения
    result = []
    for sku, item in sku_map.items():
        dev_rev = None
        if item['total']['planRev'] > 0:
            dev_rev = (item['total']['factRev'] / item['total']['planRev'] - 1) * 100
        
        smo_dev = None
        if item['total']['smo25m'] > 0:
            smo_dev = (item['total']['smo26m'] / item['total']['smo25m'] - 1) * 100
        
        result.append({
            **item,
            'total': {
                **item['total'],
                'devRev': dev_rev,
                'smoDev': smo_dev
            }
        })
    
    # Сортировка по выручке
    result.sort(key=lambda x: x['total']['factRev'], reverse=True)
    
    # Пагинация
    page = int(request.args.get('page', 0))
    page_size = 50
    start = page * page_size
    end = start + page_size
    
    return jsonify({
        'ok': True, 
        'rows': result[start:end], 
        'total': len(result),
        'hasMore': end < len(result),
        'filters': {
            'statuses': list(set([r['status'] for r in result if r['status']])),
            'abc': list(set([r['abc'] for r in result if r['abc']])),
            'xyz': list(set([r['xyz'] for r in result if r['xyz']])),
            'categories': list(set([r['cat'] for r in result if r['cat']]))
        }
    })

@app.route('/api/history/<sku>', methods=['GET'])
def get_history(sku):
    """Получить исторические данные по SKU для графика"""
    worksheet = get_worksheet(WORKSHEETS['history_2026'])
    data = get_all_data(worksheet)
    
    if not data:
        return jsonify({'ok': False, 'error': 'Не удалось загрузить исторические данные'})
    
    # Фильтруем по SKU
    filtered = [r for r in data if safe_str(r.get('Артикул')) == str(sku)]
    
    if not filtered:
        return jsonify({'ok': False, 'error': f'Нет данных для SKU {sku}'})
    
    # Группируем по каналам и месяцам
    channels_data = {}
    
    for row in filtered:
        channel = safe_str(row.get('Канал'))
        if not channel:
            channel = 'Неизвестно'
        
        if channel not in channels_data:
            channels_data[channel] = {'months': {}}
        
        month = row.get('Месяц2', '')
        if month:
            # Извлекаем месяц из даты (MM.YYYY)
            month_str = month
            if '.' in month:
                parts = month.split('.')
                if len(parts) >= 2:
                    month_str = f"{parts[1]}-{parts[2]}" if len(parts) >= 3 else month
            
            if month_str not in channels_data[channel]['months']:
                channels_data[channel]['months'][month_str] = {'qty': 0, 'rev': 0}
            
            channels_data[channel]['months'][month_str]['qty'] += safe_float(row.get('Сумма по полю Количество'))
            channels_data[channel]['months'][month_str]['rev'] += safe_float(row.get('Сумма по полю Оборот'))
    
    # Формируем результат
    result = {}
    for channel, data_ch in channels_data.items():
        monthly = []
        for month, vals in sorted(data_ch['months'].items()):
            avg = vals['rev'] / vals['qty'] if vals['qty'] > 0 else 0
            monthly.append({
                'ym': month,
                'qty': vals['qty'],
                'rev': vals['rev'],
                'avg': avg
            })
        result[channel] = {'monthly': monthly, 'weekly': []}
    
    return jsonify({'ok': True, 'channelData': result, 'sku': sku})

@app.route('/api/filters', methods=['GET'])
def get_filters():
    """Получить доступные значения для фильтров"""
    worksheet = get_worksheet(WORKSHEETS['sop_sku'])
    data = get_all_data(worksheet)
    
    if not data:
        return jsonify({'ok': False, 'error': 'Не удалось загрузить данные'})
    
    statuses = set()
    abcs = set()
    xyzs = set()
    categories = set()
    
    for row in data:
        if row.get('Статус'):
            statuses.add(safe_str(row.get('Статус')))
        if row.get('ABC'):
            abcs.add(safe_str(row.get('ABC')))
        if row.get('XYZ'):
            xyzs.add(safe_str(row.get('XYZ')))
        if row.get('Категория'):
            categories.add(safe_str(row.get('Категория')))
    
    return jsonify({
        'ok': True,
        'statuses': sorted([s for s in statuses if s]),
        'abc': sorted([a for a in abcs if a]),
        'xyz': sorted([x for x in xyzs if x]),
        'categories': sorted([c for c in categories if c])
    })

@app.route('/api/health', methods=['GET'])
def health():
    """Проверка здоровья сервера и соединения с Google Sheets"""
    worksheet = get_worksheet(WORKSHEETS['sop_tot'])
    data = get_all_data(worksheet)
    
    return jsonify({
        'ok': True,
        'google_sheets_connected': data is not None,
        'rows_count': len(data) if data else 0,
        'timestamp': datetime.now().isoformat()
    })

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 8080))
    app.run(host='0.0.0.0', port=port, debug=False)