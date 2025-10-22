import redis
import json
import hashlib
import time
from functools import wraps
from flask import Flask, request, jsonify

app = Flask(__name__)

try:
    redis_client = redis.Redis(
        host='localhost',
        port=6379,
        db=0,
        decode_responses=True,
        socket_connect_timeout=3
    )
    redis_client.ping()
    print("Redis connected successfully")
except redis.ConnectionError as e:
    print(f"Redis connection failed: {e}")


def cache(ttl=30): #time to live в секундах
    """
    Декоратор для кэширования результатов функций
    """

    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            # уникальный ключ на основе функции и аргументов
            func_name = func.__name__
            args_str = str(args) + str(sorted(kwargs.items()))

            # Хэшируем для создания компактного ключа
            key = f"cache:{func_name}:{hashlib.md5(args_str.encode()).hexdigest()}"

            try:
                # Пытаемся получить данные из кэша
                cached_result = redis_client.get(key)

                if cached_result is not None:
                    print(f"Cache HIT for {func_name}")
                    return json.loads(cached_result)

                # Если в кэше нет - выполняем функцию
                print(f"Cache MISS for {func_name}, computing...")
                result = func(*args, **kwargs)

                # Сохраняем результат в кэш
                redis_client.setex(key, ttl, json.dumps(result))
                print(f"Cached result for {func_name} (TTL: {ttl}s)")

                return result

            except Exception as e:
                print(f"Cache error for {func_name}: {e}")
                return func(*args, **kwargs)

        return wrapper

    return decorator


# slow functions

@cache(ttl=30)
def slow_fibonacci(n):
    print(f"Computing fibonacci({n})...")
    time.sleep(2)  # Имитация медленной операции
    if n <= 1:
        return n
    return slow_fibonacci(n - 1) + slow_fibonacci(n - 2)


@cache(ttl=60)
def expensive_calculation(x, y, operation="multiply"):
    print(f"Computing {operation}({x}, {y})...")
    time.sleep(3)  # Имитация долгого вычисления

    if operation == "multiply":
        result = x * y
    elif operation == "add":
        result = x + y
    elif operation == "power":
        result = x ** y
    else:
        result = 0

    return {
        'operation': operation,
        'x': x,
        'y': y,
        'result': result,
        'computed_at': time.time()
    }


@cache(ttl=15)
def get_weather(city):
    """Имитация запроса к API погоды"""
    print(f"Fetching weather for {city}...")
    time.sleep(1)

    import random
    temperatures = {
        'Moscow': random.randint(-10, 25),
        'London': random.randint(5, 20),
        'Tokyo': random.randint(10, 30),
        'New York': random.randint(0, 25)
    }

    return {
        'city': city,
        'temperature': temperatures.get(city, 20),
        'humidity': random.randint(30, 90),
        'timestamp': time.time()
    }


# Flask endpoints

@app.route('/')
def hello():
    return jsonify({
        'message': 'Flask Redis Caching Demo',
        'endpoints': {
            '/fibonacci/<n>': 'Compute Fibonacci (slow, cached 30s)',
            '/calculate/<x>/<y>': 'Expensive calculation (cached 60s)',
            '/weather/<city>': 'Get weather (cached 15s)',
            '/cache/status': 'Cache statistics',
            '/cache/clear': 'Clear all cache (POST)'
        }
    })


@app.route('/fibonacci/<int:n>')
def fibonacci_endpoint(n):
    if n > 35:
        return jsonify({'error': 'Too large number'}), 400

    start_time = time.time()
    result = slow_fibonacci(n)
    computation_time = time.time() - start_time

    return jsonify({
        'number': n,
        'fibonacci': result,
        'computation_time': round(computation_time, 2),
        'cached': computation_time < 1.0  # Если быстро - значит из кэша
    })


@app.route('/calculate/<int:x>/<int:y>')
def calculate_endpoint(x, y):
    operation = request.args.get('operation', 'multiply')

    start_time = time.time()
    result = expensive_calculation(x, y, operation)
    computation_time = time.time() - start_time

    result['computation_time'] = round(computation_time, 2)
    result['cached'] = computation_time < 1.0

    return jsonify(result)


@app.route('/weather/<city>')
def weather_endpoint(city):
    start_time = time.time()
    result = get_weather(city)
    computation_time = time.time() - start_time

    result['computation_time'] = round(computation_time, 2)
    result['cached'] = computation_time < 0.5

    return jsonify(result)


@app.route('/cache/status')
def cache_status():
    """Статус кэша"""
    try:
        # Получаем все ключи кэша
        cache_keys = redis_client.keys("cache:*")

        cache_info = {}
        for key in cache_keys:
            ttl = redis_client.ttl(key)
            cache_info[key] = {
                'ttl': ttl,
                'type': key.split(':')[1]  # Имя функции
            }

        return jsonify({
            'total_cached_items': len(cache_keys),
            'cache_entries': cache_info,
            'redis_status': 'connected' if redis_client.ping() else 'disconnected'
        })

    except Exception as e:
        return jsonify({
            'error': f'Failed to get cache status: {str(e)}',
            'redis_status': 'error'
        })


@app.route('/cache/clear', methods=['POST'])
def clear_cache():
    """Очистка всего кэша"""
    try:
        cache_keys = redis_client.keys("cache:*")
        if cache_keys:
            redis_client.delete(*cache_keys)

        return jsonify({
            'message': 'Cache cleared successfully',
            'cleared_items': len(cache_keys)
        })

    except Exception as e:
        return jsonify({
            'error': f'Failed to clear cache: {str(e)}'
        }), 500


@app.route('/cache/clear/<func_name>', methods=['POST'])
def clear_function_cache(func_name):
    """Очистка кэша конкретной функции"""
    try:
        pattern = f"cache:{func_name}:*"
        cache_keys = redis_client.keys(pattern)
        if cache_keys:
            redis_client.delete(*cache_keys)

        return jsonify({
            'message': f'Cache cleared for {func_name}',
            'cleared_items': len(cache_keys)
        })

    except Exception as e:
        return jsonify({
            'error': f'Failed to clear cache: {str(e)}'
        }), 500


if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)