'use strict';

// Every text of the page itself, in each language under the same keys. A word that comes from the state object is
// looked up in the tables of the language; an unknown word is shown as it is.
//
// `help` holds the sections of the help. A text there is a paragraph, a list in it is a list of points, and
// {control: 'notify'} is the place of the switch for notifications. `...` marks code and [[...]] marks a key of the
// keyboard. {name} is another text of the same language, or a value that the script gives.
const PANEL_STRINGS = {
  en: {
    title: 'devenv panel',
    languageName: 'English',
    language: 'Language',
    loading: 'Loading…',
    noToken: 'Open the address that "devenv panel" printed in the terminal.',
    offline: 'The panel does not answer. The page shows the last state it got.',
    tabs: 'Parts of the panel',
    tabInbox: 'Questions',
    tabConveyor: 'Conveyor',
    tabAddons: 'Add-ons',
    tabHelp: 'Help',
    countOwner: 'waiting for you: {n}',
    countNotices: 'notices: {n}',
    theme: 'Theme',
    themeSystem: 'system',
    themeLight: 'light',
    themeDark: 'dark',
    workspacePath: 'Workspace folder: {path}',

    inboxOff: 'The switch "Questions on the panel" is off: agents ask new questions in the terminal. Open cards can still be answered here.',
    doNext: 'Do this next:',
    nothingNext: 'nothing, no question waits for you.',
    groupWaiting: 'Waiting for you',
    groupSent: 'Sent',
    groupLater: 'Later',
    groupLost: 'Connection lost',
    emptyList: 'No cards.',
    openHelp: 'How the panel works',
    sessionNotices: 'Notices about files of sessions: {n}.',
    showNotices: 'Show in Add-ons',
    backToList: '← Back to the list',
    waits: 'waits {time}',
    sentAt: 'sent at {time}',
    underMinute: 'under a minute',
    minutes: '{m} min',
    hours: '{h} h {m} min',
    days: '{d} d {h} h',
    blocking: '■ blocking',
    canWait: '□ can wait',
    markSent: '✓ sent',
    markLater: '◷ later',
    markLost: '✕ connection lost',
    markChanged: '! card changed',
    markDraft: '✎ draft',

    asks: 'asked by {agent} ({session})',
    recommended: '★ recommended',
    chosen: '✓ chosen',
    sentChoice: '✓ sent',
    undo: 'Can it be undone:',
    whyNow: 'Why now:',
    details: 'Details:',
    cardId: 'card {id}',
    ownAnswer: 'Your own answer',
    send: 'Send',
    chooseFirst: 'First choose an option or type your own answer.',
    sendNamed: 'Send: {what}',
    plusText: '{choice} + your text',
    yourText: 'your text “{text}”',
    later: 'Later',
    notLater: 'Take back “later”',
    seen: 'Seen',
    copy: 'Copy',
    copied: '✓ Copied',
    copyFailed: 'Copy failed: select the text by hand',
    noTemplate: 'No command template is set on the host, so this is only the path of the script. Run it on the host.',
    noCommand: 'The panel gave no command for this card. Run this script on the host.',
    stop: '⛔ Answer in the terminal of the session.',
    changed: '! The card changed after your answer: the answer does not count. Answer in the terminal.',
    lost: '✕ This session\'s connection is lost.',
    nextMessage: 'This session does not wake by itself: it sees the answer at your next message to it.',
    notTaken: '✓ Sent. The session has not taken it yet.',
    youSent: 'You sent at {time}:',
    sentText: 'text: {text}',
    sentSeen: 'the mark “seen”',
    cardGone: 'This card is no longer in the list. Choose another one.',
    noCards: 'There are no open questions.',

    sessions: 'Sessions',
    noSessions: 'No session with a panel is connected.',
    connected: '● connected',
    sessionSince: 'since {time} · open cards: {n}',
    keysOptions: 'Keys: ↑ ↓ another card, 1–{n} choose, Enter sends, ? opens the help.',
    keysText: 'Keys: ↑ ↓ another card, Enter sends, ? opens the help.',
    keysNote: 'Keys: ↑ ↓ another card, ? opens the help.',
    recent: 'Recent cards ({n})',

    ticketCounts: 'Ticket files: {total}. Without a State field, not shown: {hidden}. Read at {time}.',
    why: 'Why?',
    leftOut: '{n} items are not shown: the board is over its size limit',
    stationEmpty: 'nothing here',
    doneItems: '{ticket}: {n}',
    state: 'State',
    waitingFor: 'Waiting for',
    nextStep: 'Next step',
    evidence: 'Evidence',
    file: 'File',
    station: 'Column',

    addonName: 'Name',
    addonWhat: 'What it does',
    addonAgents: 'Agents',
    addonConfigured: 'Configured',
    byWorkspace: 'described by the workspace',
    on: 'on',
    off: 'off',
    switchesOnHost: 'The switches are kept on the host: agents can read them but cannot change them.',
    notices: 'Notices',
    noNotices: 'No notices.',
    startFolder: 'Start folder:',

    notify: 'Notify me about new questions',
    notifyWhat: 'The browser shows a notification for each new question while this page is open but not in view.',
    notifyMissing: '! This browser has no notifications, so this stays off.',
    notifyRefused: '! The browser does not allow notifications for this page, so this stays off. Allow them in the settings of the browser first.',

    sent: '✓ Sent. The session has not taken it yet.',
    saved: '✓ Saved.',
    failed: '! The request failed ({code}).',

    errors: {
      'bad-request': '! The panel did not accept the request.',
      'no-such-card': '! This card is no longer there.',
      'card-changed': '! The card changed: look at it again.',
      'draft-dropped': '! The card changed, so your draft is gone. Look at the card again.',
      'already-answered': '! This card already has an answer.',
      'not-answerable': '! This card takes no answer here: answer in the terminal of the session.',
      'session-not-connected': '! The connection to this session is lost: nothing was sent.',
      'no-such-switch': '! The panel does not know this switch.',
      'no-answer': '! The panel did not respond. Look at the card before you send again.'
    },
    stations: {
      plan: 'Plan and build',
      review: 'Review',
      checks: 'Checks',
      owner: 'Owner',
      'pr-ci': 'PR and CI',
      done: 'Done'
    },
    states: {
      ready: 'ready',
      working: 'working',
      verifying: 'verifying',
      review: 'in review',
      done: 'done',
      blocked: '■ blocked'
    },
    waiting: {
      owner: '● waits for: you',
      agent: '▶ waits for: an agent',
      host: '⧗ waits for: the host',
      ci: '⚙ waits for: CI',
      dependency: '⛓ waits for: another task',
      none: '– waits for nobody'
    },
    waitingOther: 'waits for: {who}',
    closing: {
      taken: 'taken by the session',
      'answered-in-chat': 'answered in the chat',
      withdrawn: 'withdrawn'
    },
    sources: {
      session: 'Session',
      workspace: 'Workspace'
    },
    problems: {
      'symbolic-link': 'It is a symbolic link: not read.',
      'not-a-regular-file': 'It is not a regular file: not read.',
      'more-than-one-link': 'The file has more than one hard link: not read.',
      'too-large': 'The file is too large: not read.',
      'bad-json': 'The file is not valid JSON.',
      invalid: 'The file does not pass the checks.',
      'bad-name': 'The file name is not allowed.',
      'too-many': 'There are too many files: the rest is not read.',
      unreadable: 'The file cannot be read.',
      'reserved-id': 'This id belongs to the panel: the description is not used.',
      cut: 'The answer of the panel was too large: some cards are left out.'
    },
    builtIn: {
      inbox: {
        title: 'Questions on the panel',
        what: 'Agents send their questions here as cards. When it is off, they ask in the terminal.'
      }
    },
    help: [
      {
        id: 'page',
        title: 'What this page is',
        parts: [
          'This is one place where you answer the questions of all agent sessions of this directory. A session sends a question as a card, you answer it here, and the session takes the answer.',
          'The panel runs on your computer, and only this computer can open it. Each directory has its own panel.'
        ]
      },
      {
        id: 'answer',
        title: 'How to answer',
        parts: [
          'An answer to a question takes two steps. First choose an option with a click or a digit, or type your own text. Then press “{send}” or [[Enter]]. The button names what it will send.',
          'After you send an answer, you cannot change it here.',
          'What a card asks of you:',
          [
            'A choice, with 2 to {maxOptions} options: choose one, or type your own text, or do both.',
            'A confirmation: the same, with two options.',
            'A free text: type the answer.',
            'A script to run on the host: copy the command and run it in a terminal of the host. If there is no command, the card shows the path of the script. The panel does not tell the session that you ran it: if the session does not see the result by itself, tell it in its terminal.',
            'A note: read it and press “{seen}”.',
            'A stop: there is nothing to answer here. Go to the terminal of the session.'
          ],
          'Read a script before you run it: a session can write the script, and can change it after the card.'
        ]
      },
      {
        id: 'sent',
        title: 'What happens after you send',
        parts: [
          'The card is “{markSent}” until the session takes the answer. Then it moves to the recent cards.',
          'Some sessions do not wake by themselves. Such a session takes the answer when its agent next runs `owner-ask check`, usually at your next message to it. Its card says so.',
          'An answer is a choice inside the task that the session already has. It is not a permission to commit, push, merge, deploy or install: the session must ask for those in its terminal. The agent is told so with every answer, but nothing enforces it.'
        ]
      },
      {
        id: 'marks',
        title: 'Marks in the list',
        parts: [
          [
            '“{blocking}”: the session says that it cannot go on without you. These cards come first.',
            '“{canWait}”: the session does not need the answer at once.',
            '“{markSent}”: you answered, and the session has not taken the answer yet.',
            '“{markDraft}”: you chose or typed something and did not send it. A reload of the page removes it.',
            '“{markLater}”: you put the card off.',
            '“{markLost}”: the panel does not see a running session, so nothing can be sent to it.',
            '“{markChanged}”: the session changed the card after your answer, or the stored answer can no longer be read. The answer does not count. Answer in the terminal.'
          ]
        ]
      },
      {
        id: 'later',
        title: 'The button “{later}”',
        parts: [
          'It moves the card to a group further down in your list, and nothing more. The session is not told and still waits. You can take the card back with a button in its details.'
        ]
      },
      {
        id: 'keys',
        title: 'Keys',
        parts: [
          [
            '[[↑]] [[↓]]: the card above or below in the list.',
            '[[1]] to [[{maxOptions}]]: choose an option. The same digit again takes the choice back.',
            '[[Enter]]: sends what you chose or typed. On a button that does something else, it presses that button.',
            '[[?]]: opens this help.'
          ],
          'In a text field the arrows, the digits and [[?]] work as usual there.'
        ]
      },
      {
        id: 'conveyor',
        title: 'Conveyor',
        parts: [
          'The Conveyor shows the state of your tickets. It only reads the files `docs/<folder>/CONTEXT.md` in the workspace folder.',
          'A ticket appears when the first status block of its file is a quote and has a `State` line with a known word, for example `> - **State.** working`. The stages:',
          [
            'Plan and build: the state is `ready`, `working` or `blocked`.',
            'Review: the state is `review`.',
            'Checks: the state is `verifying`.',
            'Owner: the ticket waits for you, its line `Waiting for` starts with `owner`.',
            'PR and CI: the ticket waits for CI, its line `Waiting for` starts with `ci`.',
            'Done: the state is `done`.'
          ],
          'If the file has a table with a `State` column under `## Work`, the board shows the rows with a known state in place of the ticket. A ticket that waits for you or for CI has one more item in that stage.',
          'A file without a known `State` is only counted: the panel cannot tell its stage.'
        ]
      },
      {
        id: 'addons',
        title: 'Add-ons and notices',
        parts: [
          'The switch “Questions on the panel” is on by default. When it is off, `owner-ask` refuses new cards and tells the agent to ask in the terminal. You can still answer the open cards here.',
          'The other rows describe tools of your workspace. The texts come from the files `.agents/addons/*.conf`. The panel shows them and runs nothing from them.',
          'A notice tells you about a file that the panel refused, or about a limit that was reached. It names the file and the reason. It never shows a value from the file.'
        ]
      },
      {
        id: 'agents',
        title: 'For agents',
        parts: [
          'A session sends cards and takes answers with the command `owner-ask`:',
          [
            '`owner-ask status`: says whether cards can go to the panel.',
            '`owner-ask submit [FILE]`: puts a card on the panel, from a file or from the standard input, and prints its id.',
            '`owner-ask wait ID [--timeout SECONDS]`: waits for the answer to one card.',
            '`owner-ask check`: takes the answers that are there, without waiting.',
            '`owner-ask close ID --reason REASON`: closes a card. The reason is `answered-in-chat` or `withdrawn`.',
            '`owner-ask list`: lists the open cards of this session.'
          ]
        ]
      },
      {
        id: 'settings',
        title: 'Start and settings',
        parts: [
          { control: 'notify' },
          'Start the panel on the host, in the directory of the sessions: `devenv panel [--port N] [--lang CODE]`. It prints an address. Each start makes a new one, so open the new address after a restart.',
          'You can set these in your shell or in `.env.local` next to the launcher:',
          [
            '`DEVENV_PANEL_LANG`: the language of the page, like `--lang`. If you chose a language with the buttons at the top, this browser keeps your choice.',
            '`DEVENV_PANEL_HOST_RUN`: the command on the card of a script. It must hold `{script}` and may hold `{workspace}`.',
            '`DEVENV_PANEL=off`: starts a session without the panel.'
          ],
          'Sessions started before the panel was installed are not listed here. `devenv sessions` lists all running sessions.',
          'Cards, answers and settings are files on the host. By default they are in `~/.local/state/devenv-panel`, or in `$XDG_STATE_HOME/devenv-panel` when that variable is set.'
        ]
      }
    ]
  },
  ru: {
    title: 'Пульт',
    languageName: 'Русский',
    language: 'Язык',
    loading: 'Загрузка…',
    noToken: 'Откройте адрес, который команда «devenv panel» напечатала в терминале.',
    offline: 'Пульт не отвечает. На странице последнее полученное состояние.',
    tabs: 'Разделы пульта',
    tabInbox: 'Вопросы',
    tabConveyor: 'Конвейер',
    tabAddons: 'Надстройки',
    tabHelp: 'Справка',
    countOwner: 'ждут вас: {n}',
    countNotices: 'замечаний: {n}',
    theme: 'Тема',
    themeSystem: 'системная',
    themeLight: 'светлая',
    themeDark: 'тёмная',
    workspacePath: 'Рабочая папка: {path}',

    inboxOff: 'Переключатель «Вопросы на пульт» выключен: новые вопросы агенты задают в терминале. На открытые карточки можно ответить здесь.',
    doNext: 'Сделать сейчас:',
    nothingNext: 'ничего, вопросов к вам нет.',
    groupWaiting: 'Ждут вас',
    groupSent: 'Отправлено',
    groupLater: 'Отложено',
    groupLost: 'Связь потеряна',
    emptyList: 'Карточек нет.',
    openHelp: 'Как работает пульт',
    sessionNotices: 'Замечаний о файлах сессий: {n}.',
    showNotices: 'Показать в надстройках',
    backToList: '← Назад к списку',
    waits: 'ждёт {time}',
    sentAt: 'отправлено в {time}',
    underMinute: 'меньше минуты',
    minutes: '{m} мин',
    hours: '{h} ч {m} мин',
    days: '{d} дн {h} ч',
    blocking: '■ блокирует',
    canWait: '□ может подождать',
    markSent: '✓ отправлено',
    markLater: '◷ отложено',
    markLost: '✕ связь потеряна',
    markChanged: '! карточка изменена',
    markDraft: '✎ черновик',

    asks: 'спрашивает {agent} ({session})',
    recommended: '★ рекомендую',
    chosen: '✓ выбрано',
    sentChoice: '✓ отправлено',
    undo: 'Можно отменить:',
    whyNow: 'Почему сейчас:',
    details: 'Подробности:',
    cardId: 'карточка {id}',
    ownAnswer: 'Свой ответ',
    send: 'Отправить',
    chooseFirst: 'Сначала выберите вариант или напишите свой ответ.',
    sendNamed: 'Отправить: {what}',
    plusText: '{choice} + ваш текст',
    yourText: 'ваш текст «{text}»',
    later: 'Позже',
    notLater: 'Вернуть из отложенных',
    seen: 'Видел',
    copy: 'Копировать',
    copied: '✓ Скопировано',
    copyFailed: 'Не вышло: выделите вручную',
    noTemplate: 'На хосте не задан шаблон команды, поэтому здесь только путь к скрипту. Запустите его на хосте.',
    noCommand: 'Пульт не дал команду для этой карточки. Запустите этот скрипт на хосте.',
    stop: '⛔ Ответьте в терминале этой сессии.',
    changed: '! Карточка изменилась после вашего ответа: ответ не считается. Ответьте в терминале.',
    lost: '✕ Связь с этой сессией потеряна.',
    nextMessage: 'Эта сессия не просыпается сама: ответ она увидит при вашем следующем сообщении в ней.',
    notTaken: '✓ Отправлено. Сессия ещё не забрала ответ.',
    youSent: 'Вы отправили в {time}:',
    sentText: 'текст: {text}',
    sentSeen: 'отметка «видел»',
    cardGone: 'Этой карточки в списке уже нет. Выберите другую.',
    noCards: 'Открытых вопросов нет.',

    sessions: 'Сессии',
    noSessions: 'Нет ни одной подключённой сессии с пультом.',
    connected: '● на связи',
    sessionSince: 'с {time} · открытых карточек: {n}',
    keysOptions: 'Клавиши: ↑ ↓ — другая карточка, 1–{n} — выбрать, Enter — отправить, ? — справка.',
    keysText: 'Клавиши: ↑ ↓ — другая карточка, Enter — отправить, ? — справка.',
    keysNote: 'Клавиши: ↑ ↓ — другая карточка, ? — справка.',
    recent: 'Недавние карточки ({n})',

    ticketCounts: 'Файлов задач: {total}. Без поля State, не показаны: {hidden}. Прочитано в {time}.',
    why: 'Почему?',
    leftOut: 'Не показано элементов: {n}, доска превысила предел размера',
    stationEmpty: 'здесь пусто',
    doneItems: '{ticket}: {n}',
    state: 'Состояние',
    waitingFor: 'Кого ждут',
    nextStep: 'Следующий шаг',
    evidence: 'Доказательства',
    file: 'Файл',
    station: 'Этап',

    addonName: 'Название',
    addonWhat: 'Что делает',
    addonAgents: 'Агенты',
    addonConfigured: 'Настроено',
    byWorkspace: 'описано рабочей папкой',
    on: 'вкл',
    off: 'выкл',
    switchesOnHost: 'Переключатели хранятся на хосте: агенты их читают, но изменить не могут.',
    notices: 'Замечания',
    noNotices: 'Замечаний нет.',
    startFolder: 'Папка запуска:',

    notify: 'Уведомлять о новых вопросах',
    notifyWhat: 'Браузер показывает уведомление о каждом новом вопросе, пока эта страница открыта, но не видна.',
    notifyMissing: '! В этом браузере нет уведомлений, поэтому переключатель остаётся выключенным.',
    notifyRefused: '! Браузер не разрешает уведомления для этой страницы, поэтому переключатель остаётся выключенным. Сначала разрешите их в настройках браузера.',

    sent: '✓ Отправлено. Сессия ещё не забрала ответ.',
    saved: '✓ Сохранено.',
    failed: '! Запрос не выполнен ({code}).',

    errors: {
      'bad-request': '! Пульт не принял запрос.',
      'no-such-card': '! Этой карточки уже нет.',
      'card-changed': '! Карточка изменилась: посмотрите на неё ещё раз.',
      'draft-dropped': '! Карточка изменилась, поэтому ваш черновик удалён. Посмотрите на неё ещё раз.',
      'already-answered': '! На эту карточку уже есть ответ.',
      'not-answerable': '! На эту карточку здесь ответить нельзя: ответьте в терминале сессии.',
      'session-not-connected': '! Связь с этой сессией потеряна: ничего не отправлено.',
      'no-such-switch': '! Пульт не знает такого переключателя.',
      'no-answer': '! Пульт не откликнулся. Проверьте карточку, прежде чем отправлять снова.'
    },
    stations: {
      plan: 'План и сборка',
      review: 'Ревью',
      checks: 'Проверки',
      owner: 'Владелец',
      'pr-ci': 'PR и CI',
      done: 'Готово'
    },
    states: {
      ready: 'готово к работе',
      working: 'в работе',
      verifying: 'проверяется',
      review: 'на ревью',
      done: 'сделано',
      blocked: '■ заблокировано'
    },
    waiting: {
      owner: '● ждут: вас',
      agent: '▶ ждут: агента',
      host: '⧗ ждут: хост',
      ci: '⚙ ждут: CI',
      dependency: '⛓ ждут: другую задачу',
      none: '– никого не ждут'
    },
    waitingOther: 'ждут: {who}',
    closing: {
      taken: 'забрана сессией',
      'answered-in-chat': 'отвечено в чате',
      withdrawn: 'отозвана'
    },
    sources: {
      session: 'Сессия',
      workspace: 'Рабочая папка'
    },
    problems: {
      'symbolic-link': 'Это символическая ссылка: не читается.',
      'not-a-regular-file': 'Это не обычный файл: не читается.',
      'more-than-one-link': 'У файла больше одной жёсткой ссылки: не читается.',
      'too-large': 'Файл слишком большой: не читается.',
      'bad-json': 'Файл — не правильный JSON.',
      invalid: 'Файл не проходит проверки.',
      'bad-name': 'Такое имя файла не разрешено.',
      'too-many': 'Файлов слишком много: остальные не читаются.',
      unreadable: 'Файл не удаётся прочитать.',
      'reserved-id': 'Этот идентификатор занят пультом: описание не используется.',
      cut: 'Ответ пульта оказался слишком большим: часть карточек не показана.'
    },
    builtIn: {
      inbox: {
        title: 'Вопросы на пульт',
        what: 'Агенты присылают сюда вопросы карточками. Когда выключено, спрашивают в терминале.'
      }
    },
    help: [
      {
        id: 'page',
        title: 'Что это за страница',
        parts: [
          'Здесь вы отвечаете на вопросы всех сессий агентов этой папки. Сессия присылает вопрос карточкой, вы отвечаете здесь, сессия забирает ответ.',
          'Пульт работает на вашем компьютере, и открыть его можно только с него. У каждой папки свой пульт.'
        ]
      },
      {
        id: 'answer',
        title: 'Как ответить',
        parts: [
          'Ответ на вопрос — это два шага. Сначала выберите вариант мышью или цифрой либо напишите свой текст. Потом нажмите «{send}» или [[Enter]]. На кнопке написано, что именно уйдёт.',
          'Отправленный ответ здесь уже не изменить.',
          'Чего ждёт карточка:',
          [
            'Выбор, от 2 до {maxOptions} вариантов: выберите один, напишите свой текст или сделайте и то и другое.',
            'Подтверждение: то же самое, но вариантов два.',
            'Свободный текст: напишите ответ.',
            'Скрипт для хоста: скопируйте команду и выполните её в терминале хоста. Если команды нет, на карточке стоит путь к скрипту. Пульт не сообщает сессии, что вы его запустили: если она сама не увидит результат, скажите ей об этом в её терминале.',
            'Заметка: прочитайте и нажмите «{seen}».',
            'Остановка: здесь отвечать не на что. Перейдите в терминал сессии.'
          ],
          'Прочитайте скрипт перед запуском: сессия может его написать и может изменить уже после карточки.'
        ]
      },
      {
        id: 'sent',
        title: 'Что происходит после отправки',
        parts: [
          'На карточке стоит «{markSent}», пока сессия не заберёт ответ. Потом карточка уходит в недавние.',
          'Некоторые сессии не просыпаются сами. Такая сессия заберёт ответ, когда её агент в следующий раз выполнит `owner-ask check`, обычно при вашем следующем сообщении в ней. На карточке об этом сказано.',
          'Ответ — это выбор внутри задачи, которая у сессии уже есть. Это не разрешение на коммит, push, слияние, деплой или установку: о них сессия должна спросить в своём терминале. Агенту говорят об этом с каждым ответом, но технически это ничем не закреплено.'
        ]
      },
      {
        id: 'marks',
        title: 'Пометки в списке',
        parts: [
          [
            '«{blocking}»: сессия говорит, что без вас не может продолжить. Такие карточки стоят первыми.',
            '«{canWait}»: ответ нужен сессии не сразу.',
            '«{markSent}»: вы ответили, но сессия ещё не забрала ответ.',
            '«{markDraft}»: вы что-то выбрали или написали, но не отправили. После перезагрузки страницы черновик пропадёт.',
            '«{markLater}»: вы отложили карточку.',
            '«{markLost}»: пульт не видит работающей сессии, отправить ей ничего нельзя.',
            '«{markChanged}»: сессия изменила карточку после вашего ответа, или сохранённый ответ больше не читается. Ответ не считается. Ответьте в терминале.'
          ]
        ]
      },
      {
        id: 'later',
        title: 'Кнопка «{later}»',
        parts: [
          'Она только переносит карточку в группу ниже в вашем списке. Сессия об этом не узнаёт и по-прежнему ждёт. Вернуть карточку можно кнопкой в её подробностях.'
        ]
      },
      {
        id: 'keys',
        title: 'Клавиши',
        parts: [
          [
            '[[↑]] [[↓]]: карточка выше или ниже в списке.',
            'От [[1]] до [[{maxOptions}]]: выбрать вариант. Та же цифра ещё раз снимает выбор.',
            '[[Enter]]: отправляет то, что вы выбрали или написали. На кнопке с другим действием нажимает эту кнопку.',
            '[[?]]: открывает эту справку.'
          ],
          'В поле для текста стрелки, цифры и [[?]] работают как обычно.'
        ]
      },
      {
        id: 'conveyor',
        title: 'Конвейер',
        parts: [
          'Конвейер показывает состояние ваших задач. Он только читает файлы `docs/<folder>/CONTEXT.md` в рабочей папке.',
          'Задача появляется, когда первый блок статуса в её файле оформлен цитатой и в нём есть строка `State` с известным словом, например `> - **State.** working`. Этапы:',
          [
            'План и сборка: состояние `ready`, `working` или `blocked`.',
            'Ревью: состояние `review`.',
            'Проверки: состояние `verifying`.',
            'Владелец: задача ждёт вас, её строка `Waiting for` начинается с `owner`.',
            'PR и CI: задача ждёт CI, её строка `Waiting for` начинается с `ci`.',
            'Готово: состояние `done`.'
          ],
          'Если в файле под `## Work` есть таблица со столбцом `State`, вместо задачи на доске стоят строки этой таблицы с известным состоянием. У задачи, которая ждёт вас или CI, есть ещё один элемент на этом этапе.',
          'Файл без известного `State` только посчитан: пульт не может определить его этап.'
        ]
      },
      {
        id: 'addons',
        title: 'Надстройки и замечания',
        parts: [
          'Переключатель «Вопросы на пульт» по умолчанию включён. Когда он выключен, `owner-ask` не принимает новые карточки и велит агенту спросить в терминале. На открытые карточки по-прежнему можно ответить здесь.',
          'Остальные строки описывают инструменты вашей рабочей папки. Тексты берутся из файлов `.agents/addons/*.conf`. Пульт их только показывает и ничего из них не запускает.',
          'Замечание говорит о файле, который пульт не принял, или о достигнутом пределе. В нём есть имя файла и причина. Значений из файла в нём не бывает.'
        ]
      },
      {
        id: 'agents',
        title: 'Для агентов',
        parts: [
          'Сессия отправляет карточки и забирает ответы командой `owner-ask`:',
          [
            '`owner-ask status`: говорит, можно ли отправлять карточки на пульт.',
            '`owner-ask submit [FILE]`: отправляет карточку на пульт из файла или из стандартного ввода и печатает её идентификатор.',
            '`owner-ask wait ID [--timeout SECONDS]`: ждёт ответ на одну карточку.',
            '`owner-ask check`: забирает готовые ответы и не ждёт.',
            '`owner-ask close ID --reason REASON`: закрывает карточку. Причина — `answered-in-chat` или `withdrawn`.',
            '`owner-ask list`: показывает открытые карточки этой сессии.'
          ]
        ]
      },
      {
        id: 'settings',
        title: 'Запуск и настройки',
        parts: [
          { control: 'notify' },
          'Запускайте пульт на хосте, в папке сессий: `devenv panel [--port N] [--lang CODE]`. Команда печатает адрес. При каждом запуске он новый, поэтому после перезапуска откройте новый адрес.',
          'Эти переменные можно задать в своей оболочке или в файле `.env.local` рядом с лаунчером:',
          [
            '`DEVENV_PANEL_LANG`: язык страницы, как `--lang`. Если вы выбрали язык кнопками вверху, этот браузер помнит ваш выбор.',
            '`DEVENV_PANEL_HOST_RUN`: команда на карточке со скриптом. В ней должно быть `{script}` и может быть `{workspace}`.',
            '`DEVENV_PANEL=off`: запускает сессию без пульта.'
          ],
          'Сессии, запущенные до установки пульта, здесь не видны. Все работающие сессии показывает `devenv sessions`.',
          'Карточки, ответы и настройки — это файлы на хосте. По умолчанию они лежат в `~/.local/state/devenv-panel`, а если задана эта переменная, то в `$XDG_STATE_HOME/devenv-panel`.'
        ]
      }
    ]
  }
};
