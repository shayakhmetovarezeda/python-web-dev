import redis
import time
import hashlib
from functools import wraps
from flask import Flask, request, jsonify

app = Flask(__name__)

redis_client = redis.Redis(host='localhost', port=6379, db=0, decode_responses=True)


def rate_limit(limit=10, window=60):
    """
    Декоратор для ограничения запросов
    limit: максимальное количество запросов
    window: временное окно в секундах
    """

    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            # Создаем уникальный ключ на основе IP и endpoint
            client_ip = request.remote_addr
            endpoint = request.endpoint
            key = f"rate_limit:{client_ip}:{endpoint}:{window}"

            # Получаем текущее количество запросов
            current = redis_client.get(key)

            if current is None:
                # Первый запрос в этом окне
                redis_client.setex(key, window, 1)
                current = 1
            else:
                current = int(current)
                if current >= limit:
                    # Превышен лимит
                    ttl = redis_client.ttl(key)
                    return jsonify({
                        'error': 'Rate limit exceeded',
                        'limit': limit,
                        'window': window,
                        'retry_after': ttl
                    }), 429
                else:
                    # Увеличиваем счетчик
                    redis_client.incr(key)
                    current += 1

            # Добавляем headers с информацией о лимитах
            response = f(*args, **kwargs)
            if hasattr(response, 'headers'):
                response.headers['X-RateLimit-Limit'] = limit
                response.headers['X-RateLimit-Remaining'] = limit - current
                response.headers['X-RateLimit-Window'] = window

            return response

        return decorated_function

    return decorator


def multi_rate_limit(*limits):
    """
    Декоратор для нескольких лимитов одновременно
    limits: список кортежей (limit, window)
    """

    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            client_ip = request.remote_addr
            endpoint = request.endpoint

            for limit, window in limits:
                key = f"rate_limit:{client_ip}:{endpoint}:{window}"
                current = redis_client.get(key)

                if current is None:
                    redis_client.setex(key, window, 1)
                else:
                    current = int(current)
                    if current >= limit:
                        ttl = redis_client.ttl(key)
                        return jsonify({
                            'error': 'Rate limit exceeded',
                            'limit': limit,
                            'window': window,
                            'retry_after': ttl
                        }), 429
                    else:
                        redis_client.incr(key)

            return f(*args, **kwargs)

        return decorated_function

    return decorator


# Before request callback для глобальных лимитов
@app.before_request
def global_rate_limit():
    """Глобальный лимит: 100 запросов в минуту для всех endpoint'ов"""
    client_ip = request.remote_addr
    key = f"global_limit:{client_ip}:60"
    limit = 100
    window = 60

    current = redis_client.get(key)
    if current is None:
        redis_client.setex(key, window, 1)
    else:
        current = int(current)
        if current >= limit:
            ttl = redis_client.ttl(key)
            return jsonify({
                'error': 'Global rate limit exceeded',
                'limit': limit,
                'window': window,
                'retry_after': ttl
            }), 429
        else:
            redis_client.incr(key)


# Тестовые endpoint'ы
@app.route('/')
def hello():
    return jsonify({
        'message': 'Hello World!',
        'timestamp': time.time(),
        'your_ip': request.remote_addr
    })


@app.route('/api/public')
@rate_limit(limit=5, window=30)  # 5 запросов в 30 секунд
def public_api():
    return jsonify({
        'message': 'Public API endpoint',
        'status': 'success',
        'timestamp': time.time()
    })


@app.route('/api/strict')
@rate_limit(limit=2, window=15)  # 2 запроса в 15 секунд
def strict_api():
    return jsonify({
        'message': 'Strict API endpoint',
        'status': 'success',
        'timestamp': time.time()
    })


@app.route('/api/multi')
@rate_limit(limit=1, window=5)  # 1 запрос в 5 секунд
@rate_limit(limit=3, window=30)  # 3 запроса в 30 секунд
def multi_limited_api():
    return jsonify({
        'message': 'Multi-limited API endpoint',
        'status': 'success',
        'timestamp': time.time()
    })


@app.route('/api/complex')
@multi_rate_limit((1, 5), (2, 15), (5, 60))  # 1/5s, 2/15s, 5/60s
def complex_api():
    return jsonify({
        'message': 'Complex multi-limited endpoint',
        'status': 'success',
        'timestamp': time.time()
    })


@app.route('/status')
def status():
    """Endpoint для проверки статуса Redis"""
    try:
        redis_client.ping()
        redis_status = 'connected'
    except redis.ConnectionError:
        redis_status = 'disconnected'

    return jsonify({
        'status': 'OK',
        'redis': redis_status,
        'timestamp': time.time()
    })


if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)

