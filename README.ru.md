<p align="center">
  <a href="README.md"><img alt="English" src="https://img.shields.io/badge/lang-English-blue?style=for-the-badge"></a>
  <a href="README.ru.md"><img alt="Русский" src="https://img.shields.io/badge/%D1%8F%D0%B7%D1%8B%D0%BA-%D0%A0%D1%83%D1%81%D1%81%D0%BA%D0%B8%D0%B9-red?style=for-the-badge"></a>
</p>

# horizon-mod-porter

Скиллы для Claude Code, которые переносят Java-моды Minecraft (Forge, NeoForge, Fabric, Quilt и старый Forge, версии от 1.7 до 26.x) на **[Horizon](https://playhorizon.dev)**: это Minecraft: Java Edition 26.3, переписанный на Rust.

Horizon не запускает Java-джарники, поэтому перенести мод значит **собрать его заново**:

- **Данные и ассеты** (модели, текстуры, переводы, рецепты, лут, теги) скрипт сам переводит на формат 26.3.
- **Логику** Claude переписывает на Rust через `horizon-mod-api` и собирает в `.hmod`. Это может быть мод только с контентом, WebAssembly-мод или native-мод.

Названия функций API скилл берёт только из SDK, который лежит в проекте мода, и не придумывает их. В конце он пишет честный отчёт: у каждой фичи статус ✅ перенесено, 🟡 приблизительно, ⚠️ отложено или ❌ не перенесено.

> Проект неофициальный и никак не связан с Mojang, Microsoft или командой Horizon. Уважай лицензии модов: чтобы публиковать порт мода с лицензией «All Rights Reserved», нужно разрешение автора.

## 🤖 Напиши это Claude, чтобы он сам всё установил

Открой Claude Code (терминал, десктоп-приложение или расширение для IDE) и вставь:

```text
Установи мне скиллы для портирования модов Minecraft на Horizon из репозитория
https://github.com/shadowfiendghoul/horizon-mod-porter

1. Склонируй репозиторий во временную папку.
2. Скопируй обе папки из skills/ (horizon-mod-porter и horizon-port-ultra)
   в ~/.claude/skills/, чтобы они работали во всех проектах. Если там уже есть
   папки с такими именами, сначала покажи мне, чем они отличаются, и спроси.
3. Запусти проверку инструментов с автоустановкой:
   python ~/.claude/skills/horizon-mod-porter/scripts/check_toolchain.py --kind wasm --install
   Если не хватает самого Rust, скажи мне, как его поставить.
4. Удали временную папку и коротко напиши, что установлено и что, может быть, осталось сделать мне.
```

Когда Claude закончит, открой новую сессию, и скиллы будут доступны.

## Скиллы

| Скилл | Как запускается | Что делает |
|---|---|---|
| `horizon-mod-porter` | Сам, когда просишь Claude перенести мод на Horizon. Или вручную: `/horizon-mod-porter` | Весь процесс: проверка и установка инструментов, разбор мода, оценка, что можно перенести, карта API, перенос данных, перенос логики, сборка, отчёт |
| `horizon-port-ultra` | Только когда ты сам вводишь `/horizon-port-ultra <мод.jar \| папка>` | Режим с агентами. Модель сессии (например, Opus) ведёт процесс и пишет план. Дешёвые агенты (по умолчанию Haiku) переносят задачи. Другие агенты сверяют результат с Java-кодом. Ведущая модель связывает модули и крутит цикл «сборка → исправление» |

Примеры:

```text
портируй этот мод на хоризон: C:\Downloads\mymod-1.20.1.jar
/horizon-port-ultra C:\Downloads\mymod-1.20.1.jar
/horizon-port-ultra D:\src\mymod --reviewers sonnet --kind wasm --max-build 6
```

Флаги `/horizon-port-ultra`:
- `--workers`: модель агентов, которые переписывают код (по умолчанию `haiku`);
- `--reviewers`: модель агентов-проверяющих (по умолчанию `haiku`, а `sonnet` точнее, но дороже);
- `--kind`: тип мода, `wasm`, `native` или `content`;
- `--max-build`: сколько раз повторять цикл «сборка → исправление» (по умолчанию 4).

Перед тем как тратить агентов, команда один раз покажет план и спросит подтверждение.

## Что внутри

```
skills/horizon-mod-porter/
  SKILL.md                      сам процесс
  references/                   загрузчики и эпохи версий, устройство Horizon, таблица соответствий,
                                миграция форматов данных, режим с агентами (ultracode)
  scripts/analyze_mod.py        опись джарника или исходников (читает байткод, декомпилятор не нужен)
  scripts/migrate_data.py       assets/ и data/ → формат 26.3, плюс список файлов для ручной проверки
  scripts/check_toolchain.py    cargo, rustc ≥ 1.95, wasm-цель, cargo-horizon-mod (--install ставит недостающее)
  workflows/horizon-port.js     Workflow для Claude Code: перенос → проверка → сборка и исправление
skills/horizon-port-ultra/
  SKILL.md                      команда /horizon-port-ultra
```

Скриптам нужен только Python 3.9 или новее, без сторонних библиотек.

## Установка вручную

Скопируй обе папки из `skills/` в `~/.claude/skills/` (тогда скиллы работают во всех проектах) или в `<проект>/.claude/skills/` (только в одном проекте):

```powershell
git clone https://github.com/shadowfiendghoul/horizon-mod-porter
Copy-Item -Recurse horizon-mod-porter/skills/* "$env:USERPROFILE/.claude/skills/"
```

```bash
git clone https://github.com/shadowfiendghoul/horizon-mod-porter
cp -r horizon-mod-porter/skills/* ~/.claude/skills/
```

Ещё можно скачать `.skill`-файлы со страницы [Releases](https://github.com/shadowfiendghoul/horizon-mod-porter/releases) и добавить их в Claude.

Для сборки портов нужны Rust 1.95 или новее и `cargo-horizon-mod`. Скилл сам доставит недостающее при первом запуске. Можно сделать это и руками:

```
python ~/.claude/skills/horizon-mod-porter/scripts/check_toolchain.py --kind wasm --install
```

## Статус (конец ноября 2026)

- Mod API у Horizon экспериментальный (`api = "0.2"`). Основной репозиторий `horizon-rust/horizon` на момент написания был недоступен. Пока он не вернётся, `cargo-horizon-mod` ставится из форка [`arismoko/horizon`](https://github.com/arismoko/horizon), где и сделан mod API.
- Скрипты проверены на настоящих джарниках Forge и Fabric. Workflow с агентами прошёл прогон, в котором вместо агентов стояли заглушки. Полный перенос мода на живом SDK Horizon ещё не проверялся. Issues и PR приветствуются.

## Лицензия

MIT
