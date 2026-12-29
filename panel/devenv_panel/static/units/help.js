/* global devenvPanel */
'use strict';

(() => {
  // `sections` is the help. A text there is a paragraph, a list in it is a list of points, and {control: 'notify'} is
  // the place of a control that the core owns. `...` marks code and [[...]] marks a key of the keyboard. {name} is a
  // text of the core that stands in CORE_TEXTS, or maxOptions.
  const STRINGS = {
    en: {
      tab: 'Help',

      sections: [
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
              'A script to run on the host: copy the command and run it in a terminal of the host. If there is no command, the card shows the path of the script. A line under the command says whether the part before `--` records the start and the end of your run for the tab Activity. The panel does not tell the session that you ran it: if the session does not see the result by itself, tell it in its terminal.',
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
            'The card is “{markSent}” until the session takes the answer and closes the card. Then it moves to the recent cards.',
            'Some sessions do not wake by themselves. Such a session takes the answer when its agent next runs `owner-ask check`, usually at your next message to it. Its card says so.',
            'An answer is a choice inside the task that the session already has. It is not a permission to commit, push, merge, deploy or install: the session must ask for those in its terminal. The agent is told so with every answer, but nothing enforces it. Only the switch “GitHub without questions” on the tabs Activity and Add-ons is a permission.'
          ]
        },
        {
          id: 'marks',
          title: 'Marks in the list',
          parts: [
            [
              '“{blocking}”: the session says that it cannot go on without you. These cards come first.',
              '“{canWait}”: the session does not need the answer at once.',
              '“{markSent}”: you sent an answer, and the card is still open.',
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
          id: 'activity',
          title: 'Activity',
          parts: [
            'The tab Activity shows for each session its open cards, the answers that you sent for them and its last closed cards. It does not show what a session does. A connected session stands under “Activity unknown” when the panel knows of no open card of it: the panel cannot tell whether it works.',
            'The switch “GitHub without questions” stands at a connected session of Claude, or a shell without an agent, whose image has the add-on for GitHub. It is off at the start. While it is on, pushes of task branches, pull requests and comments of all Claude conversations in that container go out without your look, and so do merges where you have allowed them. “Off” counts from the next call. It does not end a marker that a host script wrote.',
            'A session whose connection is lost has the button “Remove”, and the group has “Remove all”. They take its cards off the panel and its permission for GitHub back. While the permission is there, such a session keeps the switch, so that you can turn it off. The cards move to the folder `owner/cleared-cards` in the state folder: nothing is deleted. An agent that still waits for an answer gets none.',
            'A card with a script for the host means that the session asked for the run. The tab Questions says under the command of the card whether its part before `--` records the run. This part is the recorder of the panel: it records when your command starts and when it ends, with its exit code. The part after `--` is your own command. The panel starts nothing: you run the command.',
            'Under such a card the tab says what was recorded:',
            [
              '“No start is recorded”: there is no record. The command of the card was not run, or its record could not be written. The same line says when the card shows no command, because no command template is set, or when the command of the card has no recorder.',
              '“start recorded at …, no end yet”: the recorder still waits for the command.',
              '“start recorded at …, the end was not recorded”: the recorder is gone and wrote no end. The command can still run.',
              '“end recorded at … with exit code …”: the run is over. The codes are explained below. A code other than 0 is marked. Code 0 has no mark: it is no proof of success.',
              '“run 2”: the number of this recorded run of the card. A run without a recorded start is not counted. Only the last run is kept.',
              '“The command of this run was copied from another version of the card”: the session changed the card after you copied the command.',
              '“The record of the run cannot be read” and “The panel did not look for a record of this run”: the panel cannot tell anything about this run.'
            ],
            'The exit code is that of the command. Code 126 or 127 also comes when the command could not be started. A command that a signal ended has 128 plus the number of the signal, for example 130 after Ctrl-C. Code 130 also comes after a Ctrl-C before the command began. A command can also return such a code by itself.',
            'When the recorder cannot write the start of a run, your command runs all the same, and the tab still shows the last run that was recorded.',
            'A record does not prove what the script did: a script can end with 0 after a failure. A run with another command is not seen. A script runs with your rights, so it could change the record.',
            'Exit code 125 in your terminal can come from the runner of your workspace or from the recorder. The recorder refuses a second run of a card while the first one runs: then nothing starts, and the record stays. This helps against a double paste, but it is not a guarantee.',
            'Under a closed card the tab shows the last recorded run of its card id, with the title and the script when the record has them. The panel cannot tell for which version of the card that run was.',
            'For a card with your answer the tab shows the title and the time, not the answer.',
            'Of the closed cards it shows only the last closing notes that the panel has, at most three, with no total. The count of open cards is the count of the cards that the panel read.',
            'The tab warns when the panel reached its session limit or its answer was too large. Notices have limits too, so one about a later session can be missing.'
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
            'Some of these rows have a switch or show reports of the sessions. A switch is a wish that the tool reads; “By default” means the tool decides. A report is what a session says; it proves nothing and permits nothing. The indented line under a report is what the session wrote. A tool uses these commands:',
            [
              '`panel-addon switch ID`: reads the switch.',
              '`panel-addon report ID STATE [SUMMARY]`: reports to the panel.'
            ],
            'The block “Allowed hosts” shows the list of hosts that the sessions may reach. “Edit” opens the whole file as one text. “Save” works only after a check without errors. New sessions get the new list. Open ones get it when you press “Apply to open sessions”. A session cannot change the list.',
            'The block “GitHub without questions” has the same switch as the tab Activity, for all connected sessions in one place. A session without the switch says why. A lost session stands there while its permission is there. What the switch lets out stands under “Activity” in this help.',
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
            'Cards, answers, settings and records of runs are files on the host. By default they are in `~/.local/state/devenv-panel`, or in `$XDG_STATE_HOME/devenv-panel` when that variable is set.'
          ]
        }
      ]
    },
    ru: {
      tab: 'Справка',

      sections: [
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
              'Скрипт для хоста: скопируйте команду и выполните её в терминале хоста. Если команды нет, на карточке стоит путь к скрипту. Строка под командой говорит, записывает ли часть до `--` начало и конец запуска для вкладки «Активность». Пульт не сообщает сессии, что вы его запустили: если она сама не увидит результат, скажите ей об этом в её терминале.',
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
            'На карточке стоит «{markSent}», пока сессия не заберёт ответ и не закроет карточку. Потом карточка уходит в недавние.',
            'Некоторые сессии не просыпаются сами. Такая сессия заберёт ответ, когда её агент в следующий раз выполнит `owner-ask check`, обычно при вашем следующем сообщении в ней. На карточке об этом сказано.',
            'Ответ — это выбор внутри задачи, которая у сессии уже есть. Это не разрешение на коммит, push, слияние, деплой или установку: о них сессия должна спросить в своём терминале. Агенту говорят об этом с каждым ответом, но технически это ничем не закреплено. Разрешение даёт только переключатель «GitHub без вопросов» на вкладках «Активность» и «Надстройки».'
          ]
        },
        {
          id: 'marks',
          title: 'Пометки в списке',
          parts: [
            [
              '«{blocking}»: сессия говорит, что без вас не может продолжить. Такие карточки стоят первыми.',
              '«{canWait}»: ответ нужен сессии не сразу.',
              '«{markSent}»: вы отправили ответ, а карточка ещё открыта.',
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
          id: 'activity',
          title: 'Активность',
          parts: [
            'Вкладка «Активность» показывает по каждой сессии её открытые карточки, ваши отправленные ответы по ним и последние закрытые карточки. Что сессия делает, там не видно. Сессия на связи стоит в группе «Активность неизвестна», когда пульт не знает о её открытых карточках: работает ли она, он сказать не может.',
            'Переключатель «GitHub без вопросов» стоит у подключённой сессии Claude или у сессии, запущенной без агента (shell), если в её образе есть надстройка для GitHub. В начале он выключен. Пока он включён, ветки задач, пул-реквесты и комментарии всех диалогов Claude в этом контейнере уходят на GitHub без вашего просмотра. Слияния тоже проходят без вопроса, если вы их где-то разрешили. Выключение действует со следующего вызова. Разрешение, которое записал скрипт на хосте, оно не отменяет.',
            'У сессии, связь с которой потеряна, есть кнопка «Убрать», а у всей группы — «Убрать все». Они снимают её карточки с пульта и отменяют её разрешение для GitHub. Пока разрешение действует, переключатель у такой сессии остаётся, чтобы вы могли его выключить. Карточки переносятся в папку `owner/cleared-cards` в папке состояния: ничего не удаляется. Агент, который ещё ждёт ответа, его не получит.',
            'Карточка со скриптом для хоста значит, что сессия попросила его запустить. На вкладке «Вопросы» под командой карточки сказано, записывает ли запуск её часть до `--`. Эта часть — программа записи из пульта: она записывает, когда ваша команда началась и когда закончилась, с кодом выхода. Часть после `--` — ваша собственная команда. Пульт сам ничего не запускает: команду запускаете вы.',
            'Под такой карточкой вкладка пишет, что записано:',
            [
              '«Начало запуска не записано»: записи нет. Команду с карточки не запускали, или запись не удалось сделать. Та же строка говорит, когда на карточке нет команды, потому что шаблон команды не задан, или когда в команде карточки нет программы записи.',
              '«начало записано в …, конца ещё нет»: программа записи всё ещё ждёт команду.',
              '«начало записано в …, конец не записан»: программы записи больше нет, а конец она не записала. Команда может ещё выполняться.',
              '«конец записан в … с кодом выхода …»: запуск закончен. Что значат коды, сказано ниже. Код, отличный от 0, выделен. Код 0 не выделен: он не доказывает успех.',
              '«запуск 2»: номер этого записанного запуска карточки. Запуск без записанного начала не считается. Хранится только последний запуск.',
              '«Команда этого запуска была скопирована с другой версии карточки»: сессия изменила карточку после того, как вы скопировали команду.',
              '«Запись о запуске не читается» и «Пульт не искал запись об этом запуске»: об этом запуске пульт ничего сказать не может.'
            ],
            'Код выхода — это код команды. Код 126 или 127 бывает и тогда, когда команду не удалось запустить. Если команду завершил сигнал, код равен 128 плюс номер сигнала, например 130 после Ctrl-C. Код 130 бывает и после Ctrl-C до начала команды. Команда может и сама вернуть такой код.',
            'Если программа записи не может записать начало запуска, ваша команда всё равно выполняется, а вкладка по-прежнему показывает последний записанный запуск.',
            'Запись не доказывает, что сделал скрипт: он может завершиться с 0 и после сбоя. Запуск другой командой не виден. Скрипт работает с вашими правами, поэтому может изменить запись.',
            'Код выхода 125 в терминале может прийти от программы запуска вашей рабочей папки или от программы записи. Программа записи отказывает во втором запуске той же карточки, пока идёт первый: тогда ничего не запускается, а запись остаётся. Это помогает от двойной вставки, но ничего не гарантирует.',
            'Под закрытой карточкой вкладка показывает последний записанный запуск с её id, с названием и скриптом, если они есть в записи. Для какой версии карточки был этот запуск, пульт сказать не может.',
            'По карточке с вашим ответом вкладка показывает заголовок и время, но не сам ответ.',
            'Из закрытых карточек видны только последние записи о закрытии, которые есть у пульта, не больше трёх, без общего числа. Число открытых карточек — это число карточек, которые пульт прочитал.',
            'Вкладка предупреждает, когда пульт достиг предела числа сессий или его ответ оказался слишком большим. У замечаний тоже есть пределы, поэтому замечания о поздней сессии может не быть.'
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
            'У некоторых из этих строк есть переключатель или сообщения сессий. Переключатель — это пожелание, которое читает инструмент; «По умолчанию» значит, что инструмент решает сам. Сообщение — это то, что говорит сессия; оно ничего не доказывает и ничего не разрешает. Строка с отступом под сообщением — это то, что написала сама сессия. Инструмент пользуется такими командами:',
            [
              '`panel-addon switch ID`: читает переключатель.',
              '`panel-addon report ID STATE [SUMMARY]`: сообщает на пульт.'
            ],
            'Блок «Разрешённые адреса» показывает список адресов, к которым сессиям можно обращаться. «Изменить» открывает весь файл одним текстом. «Сохранить» работает только после проверки без ошибок. Новые сессии получат новый список, а открытые — когда вы нажмёте «Применить к открытым сессиям». Сессия изменить список не может.',
            'Блок «GitHub без вопросов» — тот же переключатель, что и на вкладке «Активность», для всех подключённых сессий в одном месте. Если у сессии его нет, там сказано почему. Сессия, связь с которой потеряна, стоит там, пока действует её разрешение. Что уходит без вопроса, описано в этой справке в разделе «Активность».',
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
            'Карточки, ответы, настройки и записи о запусках — это файлы на хосте. По умолчанию они лежат в `~/.local/state/devenv-panel`, а если задана эта переменная, то в `$XDG_STATE_HOME/devenv-panel`.'
          ]
        }
      ]
    }
  };

  // A limit of cards.py.
  const MAX_OPTIONS = 4;
  // The words of the inbox that the help names, so that both always say the same.
  const CORE_TEXTS = [
    'send', 'seen', 'later', 'blocking', 'canWait', 'markSent', 'markDraft', 'markLater', 'markLost', 'markChanged'
  ];
  const { el, fill, goTo, renderWhenChanged } = devenvPanel.ui;

  let panel = null; // set by every render
  const headings = new Map(); // id of a section -> its heading

  function render(root, entry, givenPanel) {
    panel = givenPanel;
    renderWhenChanged(root, null, () => panel.table('sections').map(helpSection));
  }

  function helpSection({ id, title, parts }) {
    const heading = el('h2', '', helpText(title));
    heading.tabIndex = -1;
    headings.set(id, heading);
    return el('section', 'box', heading, ...parts.map(helpPart));
  }

  function helpPart(part) {
    if (part.control) return panel.control(part.control);
    if (Array.isArray(part)) return el('ul', '', ...part.map((point) => el('li', '', ...helpNodes(point))));
    return el('p', '', ...helpNodes(part));
  }

  function helpText(text) {
    const words = Object.fromEntries(CORE_TEXTS.map((key) => [key, panel.t(key)]));
    return fill(text, { ...words, maxOptions: MAX_OPTIONS });
  }

  // `...` is code and [[...]] is a key of the keyboard.
  function helpNodes(text) {
    return helpText(text).split(/(`[^`]+`|\[\[[^\]]+\]\])/).map((piece) => {
      if (piece.startsWith('`')) return el('code', '', piece.slice(1, -1));
      if (piece.startsWith('[[')) return el('kbd', '', piece.slice(2, -2));
      return piece;
    });
  }

  function open(sectionId) {
    goTo(headings.get(sectionId));
  }

  devenvPanel.registerTab({ id: 'help', strings: STRINGS, showsBeforeState: true, render, open });
})();
