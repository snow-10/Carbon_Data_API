# 下載套件，於終端機
# pip install flask
# pip install PyMySQL
# pip install flask-cors 前後端連接使用

import pymysql
# import os  若要上線使用，用來讀取系統的環境變數
import calendar
from flask import Flask, request, jsonify
from datetime import date, datetime, timedelta
from flask_cors import CORS

app = Flask(__name__)
CORS(app) # 允許所有前端網頁來連線 API

# 資料庫連線
# 測試時，user, password 換成自己的 MySQL 帳號密碼
def get_db_connection():
    return pymysql.connect(
        host='localhost',
        user='root', # MySQL 帳號常為root
        password='',   # MySQL 密碼(當初下載設定的)
        database='carbon_footprint', # 資料庫名稱
        cursorclass=pymysql.cursors.DictCursor
    )

    #上線使用
    # return pymysql.connect(
    #     host=os.environ.get('DB_HOST', 'localhost'),
    #     user=os.environ.get('DB_USER', 'root'),
    #     password=os.environ.get('DB_PASSWORD', '你在本機的真實MySQL密碼'), 
    #     database=os.environ.get('DB_NAME', 'carbon_footprint'),
    #     cursorclass=pymysql.cursors.DictCursor
    # )

# 測試用途
# Thunder Client (需於延伸模組下載)
# http://127.0.0.1:5000/api/records
# POST Body 選 JSON 格式
# {
#   "user_id": 1,
#   "vehicle_id": 5,
#   "distance_km": "12.5"
# }

@app.route("/api/records", methods=['POST'])
def add_record():
    try:
        # 取得前端傳過來的 JSON 資料
        data = request.get_json()
        
        # 前端會傳送 user_id, vehicle_id, distance_km
        user_id = data.get('user_id') 
        vehicle_id = data.get('vehicle_id')
        distance_km = data.get('distance_km')
        # 日期預設今天
        usage_date = data.get('usage_date', date.today().strftime('%Y-%m-%d'))

        # 確認公里數為數字
        if distance_km is None or vehicle_id is None:
            return jsonify({"error": "缺少交通工具與公里數"}), 400
            
        try:
            distance_km = float(distance_km)
            if distance_km <= 0:
                return jsonify({"error": "公里數必須大於 0"}), 400
        except ValueError:
            return jsonify({"error": "公里數必須是數字"}), 400

        # 資料庫操作
        connection = get_db_connection()
        with connection.cursor() as cursor:
            
            # 從資料庫取出交通工具的係數
            # 從資料表查出碳排係數
            sql_get_vehicle = "SELECT emission_per_km FROM vehicles WHERE vehicle_id = %s"
            cursor.execute(sql_get_vehicle, (vehicle_id,))
            vehicle = cursor.fetchone()

            if not vehicle:
                return jsonify({"error": "找不到該交通工具選項"}), 404

            # 取出係數
            emission_per_km = float(vehicle['emission_per_km'])

            # 計算總碳排量：公里數 * 係數
            calculated_emission = distance_km * emission_per_km

            # 存入資料庫
            sql_insert_record = """
                INSERT INTO traffic_records 
                (user_id, vehicle_id, distance_km, usage_date, carbon_emission)
                VALUES (%s, %s, %s, %s, %s)
            """
            cursor.execute(sql_insert_record, (
                user_id, 
                vehicle_id, 
                distance_km, 
                usage_date, 
                calculated_emission
            ))
            
            # 寫入資料庫執行 commit 儲存
            connection.commit()

        # 關閉連線
        connection.close()

        # 輸出計算結果
        # 回傳 JSON 格式給前端，可顯示在畫面上
        return jsonify({
            "status": "success",
            "message": "交通紀錄新增成功",
            "data": {
                "user_id": user_id,
                "vehicle_id": vehicle_id,
                "usage_date": usage_date,
                "distance_km": distance_km,
                "carbon_emission": round(calculated_emission, 4) 
            }
        }), 201

    except Exception as e:
        # 如果程式執行中發生任何錯誤，回傳 500 伺服器錯誤
        return jsonify({"error": str(e)}), 500

# Thunder Client
# http://127.0.0.1:5000/api/records?user_id=1&start=2026-01-15&end=2026-03-10
# GET Query
@app.route("/api/records", methods=['GET'])
def get_records_by_date():
    try:
        # 【差異 1：GET 請求使用 request.args 取得網址列參數】
        user_id = request.args.get('user_id')
        start_date = request.args.get('start')
        end_date = request.args.get('end')

        # 確認有三個參數
        if not user_id or not start_date or not end_date:
            return jsonify({"error": "缺少使用者、開始日期或結束日期"}), 400

        connection = get_db_connection()
        with connection.cursor() as cursor:
            # 使用 JOIN 將交通工具名稱查出來
            sql_query = """
                SELECT 
                    t.record_id, 
                    t.usage_date, 
                    v.vehicle_name, 
                    t.distance_km, 
                    t.carbon_emission
                FROM traffic_records t
                JOIN vehicles v ON t.vehicle_id = v.vehicle_id
                WHERE t.user_id = %s 
                  AND t.usage_date BETWEEN %s AND %s
                ORDER BY t.usage_date ASC
            """
            # 執行 SQL
            cursor.execute(sql_query, (user_id, start_date, end_date))
            # 抓出符合條件的所有資料，變成 List
            records = cursor.fetchall()
            
            # 資料格式整理
            # 轉換成標準的字串和浮點數
            for record in records:
                record['usage_date'] = record['usage_date'].strftime('%Y-%m-%d')
                record['distance_km'] = float(record['distance_km'])
                record['carbon_emission'] = float(record['carbon_emission'])

        connection.close()

        return jsonify({
            "status": "success",
            "message": f"成功查詢到 {len(records)} 筆紀錄",
            "data": records
        }), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500


#數據分析 API：每日碳排圖表

# Thunder Client
# http://127.0.0.1:5000/api/analysis/daily
# GET Query
@app.route("/api/analysis/daily", methods=['GET'])
def get_daily_analysis():
    try:
        user_id = request.args.get('user_id')
        # 前端傳來基準日
        date_str = request.args.get('date') 

        if not user_id or not date_str:
            return jsonify({"error": "缺少必要參數 (user_id 或 date)"}), 400

        # 推算時間為星期幾
        # 將字串轉換為 datetime 物件
        target_date = datetime.strptime(date_str, '%Y-%m-%d')
        
        # Python 內建 isoweekday() 功能，星期一=1, ..., 星期日=7
        offset = target_date.isoweekday() % 7 
        
        # 減去 offset 天數，就會精準回到星期日
        start_date = target_date - timedelta(days=offset) 
        end_date = start_date + timedelta(days=6)         

        # 轉回字串，供資料庫使用
        start_str = start_date.strftime('%Y-%m-%d')
        end_str = end_date.strftime('%Y-%m-%d')

        # 資料庫分組加總
        connection = get_db_connection()
        with connection.cursor() as cursor:
            # SUM(加總)，GROUP BY(分組)
            sql_query = """
                SELECT 
                    usage_date, 
                    SUM(carbon_emission) as daily_total
                FROM traffic_records
                WHERE user_id = %s AND usage_date BETWEEN %s AND %s
                GROUP BY usage_date
                ORDER BY usage_date ASC
            """
            cursor.execute(sql_query, (user_id, start_str, end_str))
            records = cursor.fetchall()

            # 整理格式給 Chart.js
            chart_data = []
            for row in records:
                chart_data.append({
                    "date": row['usage_date'].strftime('%Y-%m-%d'),
                    "total": float(row['daily_total'])
                })

        connection.close()

        # 回傳結果，把推算出來的區間印出來確認
        return jsonify({
            "status": "success",
            "message": f"成功取得 {start_str} 到 {end_str} 的當週每日數據",
            "data": chart_data
        }), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500

#數據分析 API：每週碳排圖表

# Thunder Client
# http://127.0.0.1:5000/api/analysis/weekly?user_id=1&date=2026-06-06
# GET Query
@app.route("/api/analysis/weekly", methods=['GET'])
def get_weekly_analysis():
    try:
        user_id = request.args.get('user_id')
        date_str = request.args.get('date') 

        if not user_id or not date_str:
            return jsonify({"error": "缺少必要參數 (user_id 或 date)"}), 400

        # 找出跨月的週區間
        # 只取年月
        target_date = datetime.strptime(date_str[:7], '%Y-%m')
        
        # 當月 1 號
        first_day_of_month = datetime(target_date.year, target_date.month, 1)
        # 當月最後 1 天
        last_day_num = calendar.monthrange(target_date.year, target_date.month)[1]
        last_day_of_month = datetime(target_date.year, target_date.month, last_day_num)

        # 往前推算到星期日
        offset_start = first_day_of_month.isoweekday() % 7
        actual_start_date = first_day_of_month - timedelta(days=offset_start)

        # 往後推算到星期六
        offset_end = 6 - (last_day_of_month.isoweekday() % 7)
        actual_end_date = last_day_of_month + timedelta(days=offset_end)

        start_str = actual_start_date.strftime('%Y-%m-%d')
        end_str = actual_end_date.strftime('%Y-%m-%d')

        # 資料庫按週分組加總
        connection = get_db_connection()
        with connection.cursor() as cursor:
            # YEARWEEK(日期, 0) 將日期轉換成 'YYYYWW' 格式
            # 參數 0 代表以星期日作為一週的第一天
            sql_query = """
                SELECT 
                    YEARWEEK(usage_date, 0) as year_week, 
                    SUM(carbon_emission) as weekly_total
                FROM traffic_records
                WHERE user_id = %s AND usage_date BETWEEN %s AND %s
                GROUP BY year_week
                ORDER BY year_week ASC
            """
            cursor.execute(sql_query, (user_id, start_str, end_str))
            records = cursor.fetchall()

            chart_data = []
            for idx, row in enumerate(records):
                # idx + 1 標示出該月的第幾週
                chart_data.append({
                    "week_label": f"第 {idx + 1} 週", 
                    "year_week_code": str(row['year_week']), # 此為原始週數
                    "total": float(row['weekly_total'])
                })

        connection.close()

        return jsonify({
            "status": "success",
            "message": f"成功取得 {start_str} 到 {end_str} 的當月每週數據",
            "data": chart_data
        }), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500

#數據分析 API：每月碳排圖表

# Thunder Client
# http://127.0.0.1:5000/api/analysis/monthly?user_id=1&date=2026-06-06
# GET Query
@app.route("/api/analysis/monthly", methods=['GET'])
def get_monthly_analysis():
    try:
        user_id = request.args.get('user_id')
        date_str = request.args.get('date') 

        if not user_id or not date_str:
            return jsonify({"error": "缺少必要參數 (user_id 或 date)"}), 400

        # 處理月份與跨年計算
        # 只取前 7 個字元 'YYYY-MM'
        target_date = datetime.strptime(date_str[:7], '%Y-%m')
        
        # 起始月
        start_month = target_date.month - 2
        start_year = target_date.year
        
        # 跨年
        if start_month <= 0:
            start_month += 12
            start_year -= 1
            
        # 起始日期為該月的第一天
        start_str = f"{start_year}-{start_month:02d}-01"
        
        # 結束日期為當月的最後一天
        # calendar.monthrange 回傳 tuple (該月第一天是星期幾,有幾天)可以得知 28, 29, 30 或 31 天
        last_day = calendar.monthrange(target_date.year, target_date.month)[1]
        end_str = f"{target_date.year}-{target_date.month:02d}-{last_day}"

        # 資料庫按月分組加總
        connection = get_db_connection()
        with connection.cursor() as cursor:
            # DATE_FORMAT 將 2026-06-06 轉成 2026-06 分組
            sql_query = """
                SELECT 
                    DATE_FORMAT(usage_date, '%%Y-%%m') as month_label, 
                    SUM(carbon_emission) as monthly_total
                FROM traffic_records
                WHERE user_id = %s AND usage_date BETWEEN %s AND %s
                GROUP BY month_label
                ORDER BY month_label ASC
            """
            cursor.execute(sql_query, (user_id, start_str, end_str))
            records = cursor.fetchall()

            chart_data = []
            for row in records:
                chart_data.append({
                    "month": row['month_label'],
                    "total": float(row['monthly_total'])
                })

        connection.close()

        return jsonify({
            "status": "success",
            "message": f"成功取得 {start_str} 到 {end_str} 的前三個月數據",
            "data": chart_data
        }), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    app.run(debug=True) # 儲存後會自動更新