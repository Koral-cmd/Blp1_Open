# BLP Laboratory — BLP1 / BLP2 / DDS

Русскоязычный GUI и CLI для просмотра и конвертации текстур Warcraft III.

## Статус интеграции

- BLP1: существующий декодер/энкодер проекта.
- BLP2: добавлены зависимости image-blp и image 0.24 alias (image24) для совместимости типов изображений.
- DDS: добавлена библиотека dds.
- GUI: Glass UI, предпросмотр, Alpha-инструменты, анализ и пакетная обработка.

## Сборка

```bash
cargo test --release
cargo build --release
```

Windows GUI:

```powershell
py -3 -m pip install -r gui/requirements.txt
py -3 gui/blp_laboratory.pyw
```

## Важно

BLP2/DDS интеграция требует компиляции и round-trip проверки на реальных файлах. Добавление зависимостей само по себе не означает, что кодек уже прошёл проверку. DDS cubemap, arrays и volume требуют отдельных тестов. Не используйте эту ветку как production-конвертер до успешного CI и проверки результатов в Warcraft III.

## Форматы и следующие задачи

1. Подтвердить реальные BLP2/DDS API на выбранных версиях crates.
2. Реализовать и протестировать BLP2 decode/encode round-trip.
3. Реализовать DDS BC1/BC3 decode/encode round-trip.
4. Добавить корректное чтение mip levels и сохранение alpha.
5. Проверить совместимость полученных файлов в Warcraft III.
