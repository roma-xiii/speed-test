# HTTP Speed Test

Консольная утилита для замера скорости скачивания по HTTP(S). Загружает ресурс 10 раз последовательно, показывает прогресс и оставляет итоговую таблицу в терминале. Результат зависит от выбранного сервера.

## Запуск

Нужен Python 3.11+. Команды выполняются из корня репозитория. Подставьте свой URL файла в примерах с аргументом.

### С GNU Make на macOS, Linux или Windows
```sh
# Запуск
make run
```
```sh
# Запуск с передачей ссылки в качестве аргумента
make run URL="https://example.com/file.zip"
```

Ссылку с параметрами запроса, содержащими `&`, заключайте в кавычки:

```sh
make run URL="https://example.com/file.zip?token=abc&part=1"
```

При первом запуске команда создаёт `.venv` и устанавливает зависимости из `requirements.txt`. Без URL скрипт предложит ввести ссылку.

Если файл зависимостей изменился, следующий запуск `make install` или `make run` обновит окружение. `make check` устанавливает dev-зависимости, запускает строгую проверку типов и тесты.

### Без make на macOS или Linux
```sh
# Активация окружения
python3 -m venv .venv
```

```sh
# Установка зависимостей
.venv/bin/python -m pip install -r requirements.txt
```

```sh
# Запуск
.venv/bin/python src/speed_test.py
```

```sh
# Запуск с передачей ссылки в качестве аргумента
.venv/bin/python src/speed_test.py "https://example.com/file.zip"
```

### Без make на Windows

В PowerShell или cmd выполните:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

```powershell
.\.venv\Scripts\python.exe src\speed_test.py
.\.venv\Scripts\python.exe src\speed_test.py "https://example.com/file.zip"
```

В прямом запуске URL передаётся позиционным аргументом. Make-команды проверялись на macOS; проверка на Linux и Windows зависит от наличия этих систем в окружении.

## Метрики

| Метрика | Единица |
| --- | --- |
| Среднее время запроса | Секунды, включая ожидание ответа и чтение тела |
| Общий объём | Байты тел ответов за 10 загрузок |
| Скорость скачивания | Мбит/с, где 1 Мбит = 1 000 000 бит |

Скорость равна общему объёму в битах, делённому на суммарную длительность загрузок в секундах и на 1 000 000.
