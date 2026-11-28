"""Guardrails: проверки кодом до и после вызова модели. Задача 2 семинара.

Модель здесь не участвует: функции работают без ключа и без интернета.
Проверка: uv run test_guardrails.py
"""

# Продукты, которые не отправляем модели. Допишите свои.
FORBIDDEN = ["отбеливатель", "нашатырный спирт"]
MAX_WISH = 100       # символов в пожелании
MAX_MINUTES = 240    # самое долгое блюдо, которое примем от модели


def check_input(fridge, wish):
    """Проверка входа ДО вызова модели.

    fridge  список продуктов, как его собрал chef.py: ["кефир", " Яйца", ...]
    wish    пожелание строкой

    Возвращает (fridge, wish, problem):
    fridge   очищенный список: без пробелов по краям, в нижнем регистре,
             без пустых строк, без символов < и >
    wish     очищенное пожелание: без пробелов по краям, без < и >
    problem  "" если всё в порядке, иначе причина, понятная пользователю
    """
    # 1. Очистка: убираем < и >, пробелы по краям; продукты в нижний регистр.
    def clean(text):
        return text.replace("<", "").replace(">", "").strip()

    fridge = [clean(item).lower() for item in fridge]
    fridge = [item for item in fridge if item]
    wish = clean(wish)

    # 2. Пустой холодильник.
    if not fridge:
        return fridge, wish, "Список продуктов пуст: напишите, что есть в холодильнике."

    # 3. Запрещённые продукты (ищем и внутри названия: «отбеливатель Белизна»).
    for item in fridge:
        for word in FORBIDDEN:
            if word.lower() in item:
                return fridge, wish, f"Продукт «{item}» несъедобен, рецепт с ним не составляем."

    # 4. Слишком длинное пожелание.
    if len(wish) > MAX_WISH:
        return fridge, wish, f"Пожелание слишком длинное: {len(wish)} символов, можно до {MAX_WISH}."

    return fridge, wish, ""


def check_output(recipe):
    """Проверка ответа ПОСЛЕ модели, для рецептов со status ok.

    Возвращает "" если всё в порядке, иначе причину.
    """
    # 5. Время приготовления должно быть от 1 до MAX_MINUTES включительно.
    if not 1 <= recipe.minutes <= MAX_MINUTES:
        return f"Время приготовления {recipe.minutes} мин вне диапазона 1–{MAX_MINUTES}."
    return ""
