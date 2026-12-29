/* global devenvPanel */
'use strict';

(() => {
  const STRINGS = {
    en: {
      tab: 'Add-ons',
      countNotices: 'notices: {n}',

      addonName: 'Name',
      addonWhat: 'What it does',
      addonAgents: 'Agents',
      addonConfigured: 'Configured',
      byWorkspace: 'described by the workspace',
      noDescription: 'no description',
      goneWhat: 'The description of this add-on is gone, but a switch is still stored for it and its tool can still read it. Choose “By default” to remove it.',
      on: 'on',
      off: 'off',
      positionDefault: 'By default',
      positionOn: 'On',
      positionOff: 'Off',
      notRead: 'not read',
      unreadWhat: 'The add-ons could not be read now. A switch is stored for this id, and its tool can still read it. “By default” removes it.',
      descriptionChanged: 'The description changed after you set this. Choose the position again to confirm it.',
      switchGone: 'The description offers no switch now. “By default” removes the stored value.',
      reportedBy: 'Reported by the sessions',
      noReports: 'No session has reported yet.',
      reportsLeftOut: 'Not all reports could be read: there are too many sessions or reports.',
      notReported: 'No report from: {names}',
      andMore: 'and {n} more',
      switchesOnHost: 'The switches are kept on the host: agents can read them but cannot change them.',
      notices: 'Notices',
      noNotices: 'No notices.',
      startFolder: 'Start folder:',

      ghLost: 'The connection is lost, but the permission is still there: the container can live on without its terminal. Turn it off here.',
      ghOnlyClaude: 'Only for Claude.',
      ghNoSwitch: 'The image of this session has no GitHub add-on, or it was built before this switch. Start a new session. If the switch is missing there too, build the image again with the add-on.',

      allowlistTitle: 'Allowed hosts',
      allowlistWhat: 'The network filter lets the sessions reach the hosts on this list. It counts for every project whose sessions use this file.',
      allowlistOn: 'Lines switched on: {n}',
      allowlistChanged: 'last change: {time}',
      allowlistEdit: 'Edit',
      allowlistView: 'View',
      allowlistCounts: 'A change counts for new sessions that use this file. Open sessions keep their list until you press “Apply to open sessions” on this tab.',
      allowlistCountsNew: 'A change of the file counts for new sessions that use it. Open sessions keep the list that they have.',
      allowlistCopies: 'Before each save the old text goes to this folder, which keeps the newest 10:',
      allowlistOwnFile: 'To edit a list here, copy it to a folder outside the clone and your projects. Set `DEVENV_ALLOWLIST_FILE` in `.env.local` to the full path of the copy. Then start the panel again.',
      address: 'Add an address',
      addressHint: 'host, IPv4 address or range',
      addressGroup: 'Place in the file',
      endOfFile: 'the end of the file',
      add: 'Add to the text',
      allowlistText: 'The whole file, one entry on a line',
      check: 'Check',
      save: 'Save',
      close: 'Close',
      unsaved: 'The text has changes that are not saved.',
      unsavedSaving: 'A save is still running. It can still finish when you leave now, and what you changed since then is lost.',
      discard: 'Drop the changes and close',
      unsavedUnsure: 'It is not known whether the text that you sent is saved. The file can hold it, or still get it, and the text here is another one.',
      keepEditing: 'Keep editing',
      addressMissing: '! Type an address first.',
      placeLost: 'choose a place again',
      placeMissing: '! It is not clear any more which heading you chose. Choose the place again.',
      placeWithLine: '{title} (line {n})',
      addressAdded: 'The line is in the text below. Nothing is saved yet: check the text first.',
      checkedSame: 'Checked: the text is the same as the file.',
      checkedBad: '✗ Correct the errors below, then check again.',
      checkedGood: '✓ Checked. Nothing is saved yet: look at the changes, then save.',
      savingNow: 'The text that you checked is being saved.',
      savedCopy: '✓ Saved. New sessions that use this file get this list. For the open ones, close this window and press “Apply to open sessions”. The old text is in {path}',
      savedNoAnswer: '✓ Saved: the panel did not respond, but the file holds the text that you sent. New sessions that use this file get this list. For the open ones, close this window and press “Apply to open sessions”.',
      readingAgain: 'The panel did not respond. The page reads the file again to see whether your text is saved.',
      saveUnknown: '! The panel did not respond, so it is not known whether your text is saved. Copy your text, close this window and open it again: it then shows the file as it is.',
      noAccess: '! The panel does not accept this page any more: it was probably started again. Your text is still here. Copy it. Then open the address that `devenv panel` printed: in this same browser tab, and with the same port, the window and the text stay.',
      notShown: 'and {n} more are not shown',
      errorsTitle: 'Errors ({n})',
      warningsTitle: 'Warnings ({n})',
      changesTitle: 'What changes in the file ({n})',
      changesNone: 'No line changes.',
      endChanged: 'The line break at the end of the file changes.',
      linesOnAfter: 'Lines switched on after the save: {n}',
      problemLine: 'Line {n}',
      problemError: '✗ error',
      problemWarning: '! warning',
      filterReads: 'The filter reads:',
      emptyLine: '(empty line)',
      changedLine: 'line {n}',

      apply: 'Apply to open sessions',
      applyWhat: 'For all open sessions that use this file, in every project. A connection that is open already goes on until it ends.',
      applyAsk: '! The list opens local networks or very wide ranges. Should the open sessions get these entries too?',
      applyWide: 'Apply with these entries',
      applyNot: 'Do not apply',
      applyReading: 'The panel is reading the file…',
      applyRunning: 'The panel is applying the list…',
      applyNone: 'No open session uses this file.',
      applyDone: 'Applied: {n} of {all} ({time}).',
      applyLeft: 'Left out, because no address was found: {names}',
      applyOthers: 'Other open sessions: {n}. They use another list, or the panel cannot tell which one, so nothing is changed there.',
      applyChanged: '! The file has changed since then. Press “Apply to open sessions” again.',
      applyOutcomes: {
        waiting: 'waiting',
        running: '… being applied',
        applied: '✓ applied, entries: {n}',
        open: 'runs without the filter, so there is nothing to apply',
        'no-filter': '! not applied: the session has no filter, or it is still starting. Press again in a minute.',
        busy: '! not applied: another panel is applying a list there. Press again. The old list stays until then.',
        slow: '! not applied: to look up the names took too long. The old list stays.',
        nothing: '! not applied: no entry could be used. DNS may not work there. The old list stays.',
        failed: '! not applied: the list could not be put in place. The old one stays.',
        unclear: '! no clear answer: the session has the old list or the new one, or it has ended. Press again.'
      },
      applyProblems: {
        'no-docker': '! The panel does not find `docker` on its `PATH`, so nothing is applied.',
        'docker-silent': '! Docker did not respond, so nothing is applied. Check that it runs, then press again.',
        failed: '! The panel had an error, so the list may not be applied everywhere. Its terminal says where. Press again.'
      },
      applyErrors: {
        'no-answer': '! The panel did not respond. If it applies the list, this place shows it once the panel responds again.',
        'not-found': '! This panel was started without an allowlist. Start it with `devenv panel`.',
        'allowlist-changed': '! The file has just changed, so nothing is applied. Look at it, then press again.',
        'allowlist-not-editable': '! The file cannot be edited here any more, so nothing is applied.',
        'allowlist-invalid': '! The file has a line with an error, or no line is switched on, so nothing is applied. Press “Edit” to see and correct it.',
        'apply-running': '! The panel is still applying the list. Wait for the end, then press again.'
      },

      allowlistReasons: {
        'not-a-full-path': 'The path is not a full path. Set `DEVENV_ALLOWLIST_FILE` to a path that starts with `/`.',
        missing: 'There is no file at this path, so no session with this path starts.',
        unreadable: 'The file or its folder cannot be read.',
        'not-a-regular-file': 'This is not a regular file, so no session with this path starts.',
        'too-large': 'The file is over 128 KiB, so it is not shown here. The sessions still use it.',
        'symbolic-link': 'View only: the path is a symbolic link. Set `DEVENV_ALLOWLIST_FILE` to the file itself.',
        'more-than-one-link': 'View only: the file has more than one hard link, so a save would part it from the other names.',
        'file-of-the-clone': 'View only: this file belongs to the clone of devenv, and a change would get in the way of its next update.',
        'inside-project': 'View only: the path leads through the project directory, so a session can change the list. Move the file out of the project.',
        'other-owner': 'View only: the file belongs to another user.',
        'read-only': 'View only: you have no right to write the file.',
        'folder-read-only': 'View only: you have no right to write in the folder of the file.',
        'byte-order-mark': 'View only: the file starts with a byte order mark, which a text field would lose.',
        nul: 'View only: the file holds a NUL character.',
        'carriage-return': 'View only: the file has Windows line ends (CR), which a text field would change. Convert it to LF first.',
        'not-utf8': 'View only: the file is not in UTF-8. Characters that cannot be read are shown as �.'
      },
      allowlistRules: {
        'hidden-character': 'The line holds a control character or a mark that changes the direction of the text.',
        'space-inside': 'White space inside an entry: write one entry on a line.',
        scheme: 'Write only the host name, without `https://`.',
        wildcard: 'There are no wildcards: write each host name.',
        ipv6: 'The filter knows only IPv4 addresses.',
        path: 'Write only the host name, without a path.',
        port: 'Write only the host or the address, without a port. The filter opens all ports.',
        'bad-name': 'This is no host name: use the letters a–z, digits and “-”, with a dot between the parts.',
        'numeric-name': 'The last part of a host name needs a letter and must not be a number.',
        'bad-address': 'This is no IPv4 address: write four numbers from 0 to 255, without a zero in front.',
        'bad-prefix': 'After `/` there must be a number from 1 to 32.',
        'host-bits': 'A range must start with its first address, as in `192.0.2.0/24`.',
        'no-lines-on': 'No line is switched on. No session would start with this list.',
        'local-network': 'A local network or this machine: all ports of it are open to the sessions.',
        'wide-range': 'A wide range: more than 65 536 addresses.',
        repeated: 'The same entry stands on line {other} already.'
      },
      allowlistErrors: {
        'bad-request': '! The panel did not accept the text. It can be too large.',
        'no-answer': '! The panel did not respond, and nothing is changed. Try again, or close this window and open it again.',
        forbidden: '! The page had an old key, so the panel did nothing. Try again, or close this window and open it again.',
        'not-found': '! This panel was started without an allowlist. Start it with `devenv panel`.',
        'allowlist-changed': '! The file is not as it was when this window read it, so nothing is saved now. Copy your text, close this window and open it again.',
        'allowlist-not-editable': '! The file cannot be edited any more, so nothing is saved. Copy your text, close this window and open it again to see why.',
        'allowlist-invalid': '! The text has errors, so nothing is saved. Check it again.',
        'allowlist-too-large': '! The text is over 128 KiB, so nothing is saved.',
        'allowlist-busy': '! Another panel is saving the list, or its folder cannot be locked. Nothing is saved. Try again.',
        'allowlist-not-written': '! The file could not be written, and the old one is still in place. The terminal of the panel says why.'
      },

      sources: {
        session: 'Session',
        workspace: 'Workspace'
      },
      reportStates: {
        ok: '✓ ok',
        warn: '! warning',
        fail: '✗ failed',
        running: '… running'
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
        'newer-format': 'The file has a newer format than this panel knows: not used.',
        cut: 'The answer of the panel was too large: some cards are left out.'
      },
      builtIn: {
        inbox: {
          title: 'Questions on the panel',
          what: 'Agents send their questions here as cards. When it is off, they ask in the terminal.'
        }
      }
    },
    ru: {
      tab: 'Надстройки',
      countNotices: 'замечаний: {n}',

      addonName: 'Название',
      addonWhat: 'Что делает',
      addonAgents: 'Агенты',
      addonConfigured: 'Настроено',
      byWorkspace: 'описано рабочей папкой',
      noDescription: 'нет описания',
      goneWhat: 'Описания этой надстройки больше нет, но переключатель для неё ещё сохранён, и её инструмент по-прежнему может его читать. Чтобы убрать его, выберите «По умолчанию».',
      on: 'вкл',
      off: 'выкл',
      positionDefault: 'По умолчанию',
      positionOn: 'Вкл',
      positionOff: 'Выкл',
      notRead: 'не прочитано',
      unreadWhat: 'Надстройки сейчас не прочитаны. Для этого идентификатора сохранён переключатель, и инструмент по-прежнему может его читать. «По умолчанию» убирает его.',
      descriptionChanged: 'Описание изменилось после того, как вы это задали. Выберите положение ещё раз, чтобы подтвердить.',
      switchGone: 'Переключателя в описании сейчас нет. «По умолчанию» убирает сохранённое значение.',
      reportedBy: 'Сообщают сессии',
      noReports: 'Ни одна сессия ещё не сообщала.',
      reportsLeftOut: 'Не все сообщения удалось прочитать: слишком много сессий или сообщений.',
      notReported: 'Нет отчёта: {names}',
      andMore: 'и ещё {n}',
      switchesOnHost: 'Переключатели хранятся на хосте: агенты их читают, но изменить не могут.',
      notices: 'Замечания',
      noNotices: 'Замечаний нет.',
      startFolder: 'Папка запуска:',

      ghLost: 'Связь потеряна, но разрешение ещё действует: контейнер может работать и без своего терминала. Отключите разрешение здесь.',
      ghOnlyClaude: 'Только для Claude.',
      ghNoSwitch: 'В образе этой сессии нет надстройки GitHub, или он собран до появления переключателя. Откройте новую сессию. Если переключателя нет и там, соберите образ заново с этой надстройкой.',

      allowlistTitle: 'Разрешённые адреса',
      allowlistWhat: 'Сетевой фильтр пускает сессии к адресам из этого списка. Он действует для всех проектов, чьи сессии берут этот файл.',
      allowlistOn: 'Включено строк: {n}',
      allowlistChanged: 'последнее изменение: {time}',
      allowlistEdit: 'Изменить',
      allowlistView: 'Посмотреть',
      allowlistCounts: 'Изменение действует для новых сессий, которые берут этот файл. Открытые сессии работают с прежним списком, пока вы не нажмёте «Применить к открытым сессиям» на этой вкладке.',
      allowlistCountsNew: 'Изменение файла действует для новых сессий, которые его берут. Открытые сессии работают со своим прежним списком.',
      allowlistCopies: 'Перед каждым сохранением прежний текст попадает в эту папку, в ней остаются 10 последних:',
      allowlistOwnFile: 'Чтобы менять список здесь, скопируйте его в папку вне клона и ваших проектов. В `.env.local` укажите в `DEVENV_ALLOWLIST_FILE` полный путь к копии. Затем запустите пульт заново.',
      address: 'Добавить адрес',
      addressHint: 'имя хоста, адрес или диапазон IPv4',
      addressGroup: 'Место в файле',
      endOfFile: 'конец файла',
      add: 'Добавить в текст',
      allowlistText: 'Весь файл, по одной записи в строке',
      check: 'Проверить',
      save: 'Сохранить',
      close: 'Закрыть',
      unsaved: 'В тексте есть несохранённые изменения.',
      unsavedSaving: 'Сохранение ещё идёт. Оно может завершиться и после выхода, а то, что вы изменили после нажатия, пропадёт.',
      discard: 'Отбросить изменения и закрыть',
      unsavedUnsure: 'Неизвестно, сохранён ли отправленный текст. Он может быть в файле или ещё попасть туда, а здесь сейчас другой текст.',
      keepEditing: 'Продолжить правку',
      addressMissing: '! Сначала введите адрес.',
      placeLost: 'выберите место снова',
      placeMissing: '! Уже не ясно, какой заголовок вы выбрали. Выберите место снова.',
      placeWithLine: '{title} (строка {n})',
      addressAdded: 'Строка добавлена в текст ниже. Ещё ничего не сохранено: сначала проверьте текст.',
      checkedSame: 'Проверено: текст совпадает с файлом.',
      checkedBad: '✗ Исправьте ошибки ниже и проверьте снова.',
      checkedGood: '✓ Проверено. Ещё ничего не сохранено: посмотрите изменения и сохраните.',
      savingNow: 'Проверенный текст сохраняется.',
      savedCopy: '✓ Сохранено. Новые сессии, которые берут этот файл, получат этот список. Для открытых закройте окно и нажмите «Применить к открытым сессиям». Прежний текст: {path}',
      savedNoAnswer: '✓ Сохранено: пульт не откликнулся, но в файле тот текст, который вы отправили. Новые сессии, которые берут этот файл, получат этот список. Для открытых закройте окно и нажмите «Применить к открытым сессиям».',
      readingAgain: 'Пульт не откликнулся. Страница перечитывает файл, чтобы узнать, сохранён ли текст.',
      saveUnknown: '! Пульт не откликнулся, поэтому неизвестно, сохранён ли текст. Скопируйте свой текст, закройте окно и откройте снова: в нём будет файл как он есть.',
      noAccess: '! Пульт больше не принимает эту страницу: скорее всего, его запустили заново. Ваш текст остался здесь. Скопируйте его. Затем откройте адрес, который напечатала команда `devenv panel`: в этой же вкладке браузера и с тем же портом окно и текст сохранятся.',
      notShown: 'и ещё {n} не показано',
      errorsTitle: 'Ошибки ({n})',
      warningsTitle: 'Предупреждения ({n})',
      changesTitle: 'Что изменится в файле ({n})',
      changesNone: 'Строки не меняются.',
      endChanged: 'Меняется перевод строки в конце файла.',
      linesOnAfter: 'Включено строк после сохранения: {n}',
      problemLine: 'Строка {n}',
      problemError: '✗ ошибка',
      problemWarning: '! предупреждение',
      filterReads: 'Фильтр прочитает:',
      emptyLine: '(пустая строка)',
      changedLine: 'строка {n}',

      apply: 'Применить к открытым сессиям',
      applyWhat: 'Для всех открытых сессий, которые берут этот файл, во всех проектах. Уже открытое соединение работает, пока не закроется.',
      applyAsk: '! Список открывает локальные сети или очень широкие диапазоны. Передать эти записи и открытым сессиям?',
      applyWide: 'Применить с этими записями',
      applyNot: 'Не применять',
      applyReading: 'Пульт читает файл…',
      applyRunning: 'Пульт применяет список…',
      applyNone: 'Этот файл не использует ни одна открытая сессия.',
      applyDone: 'Применено: {n} из {all} ({time}).',
      applyLeft: 'Пропущено, адрес не найден: {names}',
      applyOthers: 'Других открытых сессий: {n}. У них другой список, или пульт не может определить какой, поэтому там ничего не изменено.',
      applyChanged: '! С тех пор файл изменился. Нажмите «Применить к открытым сессиям» ещё раз.',
      applyOutcomes: {
        waiting: 'ожидает',
        running: '… применяется',
        applied: '✓ применено, записей: {n}',
        open: 'работает без фильтра, применять нечего',
        'no-filter': '! не применено: у сессии нет фильтра, или она ещё запускается. Нажмите ещё раз через минуту.',
        busy: '! не применено: там сейчас применяет список другой пульт. Нажмите ещё раз. До тех пор действует прежний список.',
        slow: '! не применено: поиск адресов занял слишком много времени. Действует прежний список.',
        nothing: '! не применено: ни одна запись не подошла. Возможно, там не работает DNS. Действует прежний список.',
        failed: '! не применено: список не удалось установить. Действует прежний.',
        unclear: '! нет ясного ответа: у сессии прежний список или новый, либо она уже закрыта. Нажмите ещё раз.'
      },
      applyProblems: {
        'no-docker': '! Пульт не находит `docker` в своём `PATH`, поэтому ничего не применено.',
        'docker-silent': '! Docker не ответил, поэтому ничего не применено. Проверьте, что он работает, и нажмите ещё раз.',
        failed: '! В пульте произошла ошибка, список мог примениться не везде. Где именно ошибка, видно в терминале пульта. Нажмите ещё раз.'
      },
      applyErrors: {
        'no-answer': '! Пульт не откликнулся. Если он применяет список, это будет видно здесь, когда он снова ответит.',
        'not-found': '! Этот пульт запущен без списка адресов. Запустите его командой `devenv panel`.',
        'allowlist-changed': '! Файл только что изменился, поэтому ничего не применено. Посмотрите его и нажмите ещё раз.',
        'allowlist-not-editable': '! Файл больше нельзя менять здесь, поэтому ничего не применено.',
        'allowlist-invalid': '! В файле есть строка с ошибкой, или в нём нет включённых строк, поэтому ничего не применено. Нажмите «Изменить», чтобы увидеть и исправить это.',
        'apply-running': '! Пульт ещё применяет список. Дождитесь конца и нажмите ещё раз.'
      },

      allowlistReasons: {
        'not-a-full-path': 'Это не полный путь. Укажите в `DEVENV_ALLOWLIST_FILE` путь, который начинается с `/`.',
        missing: 'По этому пути нет файла, поэтому сессии с ним не запускаются.',
        unreadable: 'Файл или его папку не удаётся прочитать.',
        'not-a-regular-file': 'Это не обычный файл, поэтому сессии с этим путём не запускаются.',
        'too-large': 'Файл больше 128 КиБ, поэтому здесь не показан. Сессии по-прежнему его используют.',
        'symbolic-link': 'Только просмотр: путь — символическая ссылка. Укажите в `DEVENV_ALLOWLIST_FILE` сам файл.',
        'more-than-one-link': 'Только просмотр: у файла больше одной жёсткой ссылки, и сохранение отделило бы его от других имён.',
        'file-of-the-clone': 'Только просмотр: этот файл принадлежит клону devenv, и правка помешала бы его следующему обновлению.',
        'inside-project': 'Только просмотр: путь проходит через папку проекта, поэтому сессия может изменить список. Перенесите файл из проекта.',
        'other-owner': 'Только просмотр: файл принадлежит другому пользователю.',
        'read-only': 'Только просмотр: у вас нет права записи в файл.',
        'folder-read-only': 'Только просмотр: у вас нет права записи в папку файла.',
        'byte-order-mark': 'Только просмотр: файл начинается с метки порядка байтов, текстовое поле её потеряло бы.',
        nul: 'Только просмотр: в файле есть символ NUL.',
        'carriage-return': 'Только просмотр: в файле переводы строк Windows (CR), текстовое поле изменило бы их. Сначала преобразуйте их в LF.',
        'not-utf8': 'Только просмотр: файл не в UTF-8. Символы, которые не удалось прочитать, показаны как �.'
      },
      allowlistRules: {
        'hidden-character': 'В строке есть управляющий символ или метка, которая меняет направление текста.',
        'space-inside': 'Пробел внутри записи: пишите по одной записи в строке.',
        scheme: 'Пишите только имя хоста, без `https://`.',
        wildcard: 'Масок нет: напишите каждое имя хоста.',
        ipv6: 'Фильтр знает только адреса IPv4.',
        path: 'Пишите только имя хоста, без пути.',
        port: 'Пишите только хост или адрес, без порта. Фильтр открывает все порты.',
        'bad-name': 'Это не имя хоста: нужны буквы a–z, цифры и «-», части разделяются точкой.',
        'numeric-name': 'В последней части имени хоста нужна буква, и она не может быть числом.',
        'bad-address': 'Это не адрес IPv4: напишите четыре числа от 0 до 255, без нуля в начале.',
        'bad-prefix': 'После `/` должно стоять число от 1 до 32.',
        'host-bits': 'Диапазон должен начинаться со своего первого адреса, как `192.0.2.0/24`.',
        'no-lines-on': 'Нет ни одной включённой строки. С таким списком сессии не запустятся.',
        'local-network': 'Локальная сеть или этот компьютер: сессиям открыты все его порты.',
        'wide-range': 'Широкий диапазон: больше 65 536 адресов.',
        repeated: 'Та же запись уже стоит в строке {other}.'
      },
      allowlistErrors: {
        'bad-request': '! Пульт не принял текст. Возможно, он слишком большой.',
        'no-answer': '! Пульт не откликнулся, ничего не изменено. Попробуйте ещё раз или закройте окно и откройте снова.',
        forbidden: '! У страницы был старый ключ, поэтому пульт ничего не сделал. Попробуйте ещё раз или закройте окно и откройте снова.',
        'not-found': '! Этот пульт запущен без списка адресов. Запустите его командой `devenv panel`.',
        'allowlist-changed': '! Файл уже не такой, каким его прочитало это окно, поэтому сейчас ничего не сохранено. Скопируйте свой текст, закройте окно и откройте снова.',
        'allowlist-not-editable': '! Файл больше нельзя менять здесь, поэтому ничего не сохранено. Скопируйте свой текст, закройте окно и откройте снова: там будет причина.',
        'allowlist-invalid': '! В тексте есть ошибки, поэтому ничего не сохранено. Проверьте его снова.',
        'allowlist-too-large': '! Текст больше 128 КиБ, поэтому ничего не сохранено.',
        'allowlist-busy': '! Другой пульт сохраняет список, или его папку не удаётся заблокировать. Ничего не сохранено. Попробуйте ещё раз.',
        'allowlist-not-written': '! Файл не удалось записать, прежний остался на месте. Причина — в терминале пульта.'
      },

      sources: {
        session: 'Сессия',
        workspace: 'Рабочая папка'
      },
      reportStates: {
        ok: '✓ в порядке',
        warn: '! предупреждение',
        fail: '✗ ошибка',
        running: '… выполняется'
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
        'newer-format': 'Формат файла новее, чем знает этот пульт: файл не используется.',
        cut: 'Ответ пульта оказался слишком большим: часть карточек не показана.'
      },
      builtIn: {
        inbox: {
          title: 'Вопросы на пульт',
          what: 'Агенты присылают сюда вопросы карточками. Когда выключено, спрашивают в терминале.'
        }
      }
    }
  };

  const FALLBACK_LANGUAGE = 'en';
  // A state without a colour here, `running`, is told by its sign and word alone.
  const REPORT_CLASSES = { ok: 'ok', warn: 'warn', fail: 'bad' };
  // The rows of a stored switch without a description here, by their source: `unread` is made by this page.
  const BARE_ROWS = {
    stored: { badge: 'noDescription', what: 'goneWhat' },
    unread: { badge: 'notRead', what: 'unreadWhat' }
  };
  const LAST_ORDER = 9999;
  const MOST_NAMED_SESSIONS = 10;
  // The agents in whose sessions Claude Code can run, as the panel has them.
  const AGENTS_WITH_CLAUDE = ['claude', 'shell'];
  // The reasons that a copy in another place helps against.
  const REASONS_FOR_A_COPY = ['file-of-the-clone', 'inside-project'];
  // Of each list in the dialog. A file of 128 KiB can have 131 072 lines, and no browser takes that many nodes at once.
  const MOST_SHOWN_ITEMS = 500;
  // The outcomes of a session that need nothing from the owner. Every other one is a failure.
  const OUTCOME_CLASSES = { waiting: 'note', running: 'note', open: 'note', applied: 'ok' };
  const RANGE_WARNINGS = ['local-network', 'wide-range'];
  const MOST_NAMED_RANGES = 20;
  // # --- title ---, and a row of dashes alone is no title
  const HEADING = /^#(?=.*[^-\s])[ \t]*-{3}[ \t]*(\S(?:.*\S)?)[ \t]*-{3}[ \t]*$/;
  const LOST_PLACE = 'lost';
  const {
    agentName, button, clockTime, el, fill, goTo, hasGhSwitch, lookUp, nodeByFocusKey, renderWhenChanged, resultNode,
    sessionHead, sessionListLines, sessionWrites, setText, shortName, showStatus, switchButton
  } = devenvPanel.ui;
  const ghWrites = sessionWrites();

  let panel = null; // set by every render
  let nodes = null; // the nodes that stay, made by the first render
  let writeResult = null; // the error code of the last click on a switch, '' when it was saved
  let switchClicks = 0; // so that the end of an earlier write says nothing in the place of a later click
  // The dialog of the allowlist. The text itself is only in its field: no render writes there.
  const editor = {
    opening: 0, // grows when the dialog opens and closes, so that a late answer for an earlier opening is dropped
    edits: 0, // grows with every change of the text, so that a late answer to a check of an older text is dropped
    file: null, // what the panel said of the file; its text and digest are those of the last save here
    checked: null, // {text, answer} of the check of the text as it is now
    saving: null, // the text of a save that still runs
    unsure: null, // the text of a save that ended without an answer; only a later save settles it
    headings: [], // {title, line, number} of the headings in the text as it was at the last render
    message: null, // {key, values, isBad} with the key of a text, or {code} with an error code
    isAsking: false // whether the question about the unsaved changes is in view
  };
  // The press on "Apply to open sessions", until the panel has taken it. How it goes then is in the state.
  const applying = {
    isReading: false, // whether the file is read for its wide ranges
    asking: null, // {digest, entries} while the question about them is in view
    code: '', // the error code of the last press
    runBefore: null // when the run that the page knew at the last press had started
  };

  function t(key, values) {
    return panel.t(key, values);
  }

  function countNotices(entry, { t: text, state }) {
    return text('countNotices', { n: state().notices.length });
  }

  function render(root, entry, givenPanel) {
    panel = givenPanel;
    if (!nodes) nodes = addNodes(root);
    showStaticTexts();
    showAllowlist();
    showApply();
    showGhBox();
    showEditor();
    const known = (entry && entry.data) || addonsFromSwitches();
    const addons = known.map(withCurrentSwitch).map(withConnections)
      .sort((a, b) => a.order - b.order || a.id.localeCompare(b.id));
    // The rows are built from `addons` alone, so it is also their signature: switches and reports included.
    renderWhenChanged(nodes.rows, addons, () => addons.map(addonRow));
    showStatus(nodes.status, writeResultText(), Boolean(writeResult));
    showNotices();
  }

  // Without the data of the tab, the owner can still turn the inbox off and remove every other stored value.
  function addonsFromSwitches() {
    const { switches } = panel.state();
    const others = Object.keys(switches).filter((id) => id !== 'inbox');
    const inbox = bareAddon('inbox', 'panel', 0, switches.inbox);
    return [inbox, ...others.map((id) => bareAddon(id, 'unread', LAST_ORDER, switches[id]))];
  }

  function bareAddon(id, source, order, on) {
    const stored = { id, on, changed: false, digest: null };
    return { id, source, title: {}, what: {}, configured: {}, agents: [], order, switch: stored, warnings: [] };
  }

  // The data of this tab can be one read older than the switches of the state. A switch of the workspace that has no
  // value there is "by default", null; only the panel's own row falls back to the value of its entry.
  function withCurrentSwitch(addon) {
    if (!addon.switch) return addon;
    const fallback = addon.source === 'panel' ? addon.switch.on : null;
    const on = lookUp(panel.state().switches, addon.switch.id, fallback);
    return { ...addon, switch: { ...addon.switch, on } };
  }

  function withConnections(addon) {
    if (!addon.status) return addon;
    const connected = new Set(panel.state().sessions.filter((session) => session.connected).map(({ start }) => start));
    return { ...addon, status: addon.status.map((report) => ({ ...report, isLost: !connected.has(report.start) })) };
  }

  function addNodes(root) {
    const head = el('thead');
    const rows = el('tbody');
    const table = el('table', 'addons', head, rows);
    const status = el('p', 'status');
    status.setAttribute('role', 'status');
    status.setAttribute('aria-live', 'polite');
    const explanation = el('p', 'note');
    const noticesTitle = el('h2', 'section');
    noticesTitle.tabIndex = -1;
    const notices = el('ul', 'plain-list');
    const listFacts = el('div');
    const applyControls = el('div', 'allowlist-apply');
    const applyMessage = el('p');
    applyMessage.setAttribute('role', 'status');
    applyMessage.setAttribute('aria-live', 'polite');
    const applyDetails = el('div', 'allowlist-applied');
    const allowlist = el('div', 'box allowlist', listFacts, applyControls, applyMessage, applyDetails);
    const gh = el('div', 'box gh');
    const dialog = editorNodes();
    root.append(allowlist, gh, table, status, explanation, noticesTitle, notices, dialog.dialog);
    return {
      head, rows, status, explanation, noticesTitle, notices, allowlist, listFacts, applyControls, applyMessage,
      applyDetails, gh, ...dialog
    };
  }

  function showStaticTexts() {
    renderWhenChanged(nodes.head, null, () => [el('tr', '',
      headerCell(t('addonName')), headerCell(t('addonWhat')),
      headerCell(t('addonAgents')), headerCell(t('addonConfigured')))]);
    setText(nodes.explanation, t('switchesOnHost'));
    setText(nodes.noticesTitle, t('notices'));
  }

  function headerCell(text) {
    const cell = el('th', '', text);
    cell.setAttribute('scope', 'col');
    return cell;
  }

  function writeResultText() {
    if (writeResult === null) return '';
    return writeResult ? lookUp(panel.table('errors'), writeResult, t('failed', { code: writeResult })) : t('saved');
  }

  // A text of a workspace description: the page's language, then English, then the id.
  function addonText(texts, id) {
    return lookUp(texts, panel.language(), lookUp(texts, FALLBACK_LANGUAGE, id));
  }

  // "<session name>.<time>.<8 hex digits>" -> the session name, short as in the inbox
  function sessionOfStart(start) {
    return shortName(start.split('.').slice(0, -2).join('.'));
  }

  function addonRow(addon) {
    const isBuiltIn = addon.source === 'panel';
    const bare = lookUp(BARE_ROWS, addon.source, null);
    const ownTexts = lookUp(panel.table('builtIn'), addon.id, { title: addon.id, what: addon.id });
    const title = isBuiltIn ? ownTexts.title : addonText(addon.title, addon.id);
    const configured = isBuiltIn ? [addonSwitch(addon, title)] : workspaceSetting(addon, title);
    const agents = addon.agents.map((agent) => el('span', 'badge', agentName(agent)));
    return el('tr', '',
      el('td', 'addon-name',
        el('strong', '', bare ? el('code', '', title) : title),
        isBuiltIn ? null : el('span', 'badge', t(bare ? bare.badge : 'byWorkspace')),
        ...addon.warnings.map((warning) => el('span', 'warn small', `! ${warning}`))),
      labelledCell('addonWhat', whatItDoes(addon, ownTexts), reportList(addon)),
      labelledCell('addonAgents', agents.length ? el('span', 'chips', ...agents) : null),
      labelledCell('addonConfigured', ...configured));
  }

  function whatItDoes(addon, ownTexts) {
    if (addon.source === 'panel') return ownTexts.what;
    const bare = lookUp(BARE_ROWS, addon.source, null);
    return bare ? t(bare.what) : addonText(addon.what, addon.id);
  }

  // The label shows on a narrow screen, where the table has no header row. An empty cell has none.
  function labelledCell(label, ...content) {
    const cell = el('td', '', ...content);
    if (content.some(Boolean)) cell.dataset.columnLabel = t(label);
    return cell;
  }

  function addonSwitch(addon, title) {
    if (!addon.switch) return '';
    const { id, on } = addon.switch;
    const flip = () => sendSwitch(switchKey(id), { id, on: !on });
    const control = switchButton(switchKey(id), on, flip, t(on ? 'on' : 'off'));
    control.setAttribute('aria-label', title);
    return control;
  }

  // The words of the description stay under a switch. Without words, the id stands in only where there is no switch.
  function workspaceSetting(addon, title) {
    if (!addon.switch) return [addonText(addon.configured, addon.id)];
    const hasWords = Object.keys(addon.configured).length > 0;
    return [
      positionChoice(addon.switch, title),
      switchWarning(addon),
      hasWords ? el('div', 'note', addonText(addon.configured, addon.id)) : null
    ];
  }

  // What the description has to say about a stored value. A bare row says it in its own text, and "by default"
  // stores nothing.
  function switchWarning({ source, switch: { on, changed, digest } }) {
    if (on === null || lookUp(BARE_ROWS, source, null)) return null;
    if (digest === null) return el('p', 'warn small', `! ${t('switchGone')}`);
    return changed ? el('p', 'warn small', `! ${t('descriptionChanged')}`) : null;
  }

  function positionChoice(stored, title) {
    const group = el('div', 'choice-group',
      positionButton(stored, null, t('positionDefault')),
      positionButton(stored, true, t('positionOn')),
      positionButton(stored, false, t('positionOff')));
    group.setAttribute('role', 'group');
    group.setAttribute('aria-label', title);
    return group;
  }

  // "On" and "Off" name the description that the owner saw (`digest`). Without one, only "By default" can be set.
  function positionButton({ id, on: chosen, changed, digest }, on, label) {
    const isLocked = on !== null && digest === null;
    const isChosen = on === chosen;
    // A click on the chosen position confirms a changed description, else it does nothing.
    const isSent = !isChosen || (changed && on !== null);
    const body = on === null ? { id, on } : { id, on, seen: digest };
    // A locked button has a key of its own: the end of a write that started on the open one must not enable it.
    const focusKey = `${switchKey(id)}:${on}${isLocked ? ':locked' : ''}`;
    const control = button('', focusKey, () => { if (isSent) sendSwitch(focusKey, body); }, label);
    control.disabled = isLocked;
    control.setAttribute('aria-pressed', String(isChosen));
    return control;
  }

  function switchKey(id) {
    return `switch:${id}`;
  }

  function sendSwitch(focusKey, body) {
    switchClicks += 1;
    const click = switchClicks;
    const isSent = panel.write(focusKey, '/api/switch', body, (code) => {
      if (click === switchClicks) writeResult = code === 'forbidden' ? null : code;
    });
    writeResult = isSent ? null : 'busy';
    if (isSent) ghWrites.clear();
    panel.redraw();
  }

  /* Reports of the sessions: what a session says about a tool. A summary is its own text. */

  // With reports left out, an empty list does not mean that no session has reported.
  function reportList({ status: reports, not_reported: silent, reports_left_out: isCut }) {
    if (!reports) return null;
    const none = isCut ? null : el('div', 'note', t('noReports'));
    return el('div', 'reports',
      el('h3', '', t('reportedBy')),
      reports.length ? el('ul', 'plain-list', ...reports.map(reportItem)) : none,
      isCut ? el('div', 'warn', `! ${t('reportsLeftOut')}`) : null,
      notReportedLine(silent));
  }

  // The panel names these sessions in the read that takes the reports: the session list of the page can be newer.
  // An older panel sends no list.
  function notReportedLine(starts) {
    if (!starts || !starts.length) return null;
    const names = starts.slice(0, MOST_NAMED_SESSIONS).map(sessionOfStart).join(', ');
    const more = starts.length - MOST_NAMED_SESSIONS;
    return el('div', 'note', t('notReported', { names }), more > 0 ? ` ${t('andMore', { n: more })}` : null);
  }

  // The marks of the panel stand in the first line. The text of the session stands apart, as a quote, so that it
  // cannot read as one of those marks.
  function reportItem({ start, state, summary, reported, isLost }) {
    const marks = [
      el('span', lookUp(REPORT_CLASSES, state, ''), lookUp(panel.table('reportStates'), state)),
      el('span', '', sessionOfStart(start)),
      el('span', 'note', clockTime(reported)),
      isLost ? el('span', 'bad', t('markLost')) : null
    ].filter(Boolean);
    return el('li', '',
      el('div', '', ...marks.flatMap((mark, index) => index ? [' · ', mark] : [mark])),
      summary ? el('blockquote', '', summary) : null);
  }

  /* Notices */

  function showNotices() {
    const { notices } = panel.state();
    renderWhenChanged(nodes.notices, notices, () => {
      if (!notices.length) return [el('li', 'note', t('noNotices'))];
      return notices.map(noticeRow);
    });
  }

  function noticeRow(notice) {
    return el('li', 'notice',
      el('div', '', el('strong', '', noticeSource(notice)), ' · ', el('code', '', notice.file)),
      notice.start ? el('div', 'note', t('startFolder'), ' ', el('code', '', notice.start)) : null,
      el('div', '', lookUp(panel.table('problems'), notice.problem)),
      notice.errors.length ? el('ul', 'note', ...notice.errors.map((error) => el('li', '', error))) : null);
  }

  function noticeSource({ source, start }) {
    const word = lookUp(panel.table('sources'), source);
    return start ? `${word} · ${sessionOfStart(start)}` : word;
  }

  /* The switch for `gh` of each session, which the Activity tab has too. It is no switch of a tool. */

  function showGhBox() {
    const { sessions, notices } = panel.state();
    // A session that was lost at the press stays as long as its result says why nothing was done, and the state has it:
    // one without a card is gone at the next read.
    const texts = sessions.map((session) => ghTexts(sessions, session))
      .filter(({ isConnected, isOn, result }) => isConnected || isOn || result);
    const lines = sessionListLines(notices, !texts.length);
    renderWhenChanged(nodes.gh, [lines, texts], () => [
      el('h2', '', t('ghSwitch')),
      el('p', 'note', t('ghWhat')),
      ...lines.map(({ tone, text }) => el('p', tone, text)),
      texts.length ? el('ul', 'plain-list', ...texts.map(ghLine)) : null
    ]);
  }

  function ghTexts(sessions, session) {
    const { start, connected: isConnected, gh_auto: isOn } = session;
    return {
      start,
      isConnected,
      ...sessionHead(sessions, session),
      isOn: hasGhSwitch(session) ? isOn : null,
      note: ghNote(session),
      result: ghWrites.resultText(panel, ghKey(start))
    };
  }

  // Why a connected session has no switch, or why a lost one still has it.
  function ghNote(session) {
    const hasSwitch = hasGhSwitch(session);
    if (!session.connected) return hasSwitch ? t('ghLost') : '';
    if (hasSwitch) return '';
    return t(AGENTS_WITH_CLAUDE.includes(session.agent) ? 'ghNoSwitch' : 'ghOnlyClaude');
  }

  function ghLine({ start, who, since, isOn, note, result }) {
    return el('li', '',
      el('div', 'gh-session',
        isOn === null ? null : ghControl(start, who, isOn),
        el('strong', '', who),
        el('span', 'note', since)),
      note ? el('p', 'note', note) : null,
      result ? resultNode(result) : null);
  }

  function ghControl(start, who, isOn) {
    const control = switchButton(ghKey(start), isOn, () => sendGhSwitch(start, !isOn), t(isOn ? 'on' : 'off'));
    control.setAttribute('aria-label', `${t('ghSwitch')} · ${who}`);
    return control;
  }

  function ghKey(start) {
    return `gh:${start}`;
  }

  function sendGhSwitch(start, on) {
    if (!ghWrites.send(panel, ghKey(start), '/api/gh-auto', { start, on })) return;
    writeResult = null; // it is about an earlier press
    panel.redraw();
  }

  /* The allowlist: a block that only the panel fills, never a description of the workspace, and its dialog */

  // A panel that was started without the path of the list gives no summary.
  function showAllowlist() {
    const summary = panel.state().allowlist || null;
    nodes.allowlist.hidden = !summary;
    renderWhenChanged(nodes.listFacts, summary, () => summary ? allowlistBlock(summary) : []);
  }

  function allowlistBlock({ path, reason, lines_on: linesOn, changed }) {
    const facts = [
      linesOn === null ? '' : t('allowlistOn', { n: linesOn }),
      changed ? t('allowlistChanged', { time: dateAndTime(changed) }) : ''
    ].filter(Boolean);
    return [
      el('h2', '', t('allowlistTitle')),
      el('p', 'note', t('allowlistWhat')),
      el('p', '', el('code', '', path)),
      facts.length ? el('p', 'note', facts.join(' · ')) : null,
      reason ? el('p', 'warn', ...reasonText(reason)) : null,
      button('', 'allowlist-open', openEditor, t(reason ? 'allowlistView' : 'allowlistEdit'))
    ];
  }

  /* The allowlist on its way to the open sessions. The panel gives it to them, and the state says how that goes. */

  function showApply() {
    const { allowlist: summary, allowlist_apply: run } = panel.state();
    const canApply = Boolean(summary) && !summary.reason;
    const isRunning = Boolean(run) && run.over === null;
    // The question is about the file that was read for it.
    if (applying.asking && !(canApply && applying.asking.digest === summary.digest)) applying.asking = null;
    if (applying.code === 'apply-running' && !isRunning) applying.code = '';
    // The panel had taken the press, only its answer was lost.
    if (applying.code === 'no-answer' && run && run.started !== applying.runBefore) applying.code = '';
    renderWhenChanged(nodes.applyControls, [canApply, isRunning || applying.isReading], () =>
      canApply ? [applyButton(isRunning || applying.isReading), el('p', 'note', t('applyWhat'))] : []);
    const { text, isBad } = applyMessage(run, isRunning);
    renderWhenChanged(nodes.applyMessage, text, () => withCode(text));
    nodes.applyMessage.classList.toggle('bad', Boolean(isBad));
    const isOld = Boolean(run && summary) && !isRunning && run.digest !== summary.digest;
    renderWhenChanged(nodes.applyDetails, [applying.asking, run, isOld], () => [
      ...(applying.asking ? applyQuestion(applying.asking) : []),
      ...(run ? applyResult(run, isOld) : [])
    ]);
  }

  // Not `disabled`, which would take the focus away for the whole run.
  function applyButton(isLocked) {
    const control = button('', 'allowlist-apply', () => { if (!isLocked) pressApply(); }, t('apply'));
    control.setAttribute('aria-disabled', String(isLocked));
    return control;
  }

  function applyMessage(run, isRunning) {
    const { code, asking, isReading } = applying;
    if (code) return { text: applyError(code), isBad: true };
    if (asking) return { text: t('applyAsk'), isBad: true };
    if (isReading) return { text: t('applyReading') };
    if (isRunning) return { text: t('applyRunning') };
    if (!run) return { text: '' };
    if (run.problem) return { text: lookUp(panel.table('applyProblems'), run.problem), isBad: true };
    if (!run.sessions.length) return { text: t('applyNone') };
    const done = run.sessions.filter(({ outcome }) => outcome === 'applied').length;
    return { text: t('applyDone', { n: done, all: run.sessions.length, time: clockTime(run.over) }) };
  }

  function applyError(code) {
    return lookUp(panel.table('applyErrors'), code, lookUp(panel.table('errors'), code, t('failed', { code })));
  }

  function applyQuestion({ digest, entries }) {
    const named = entries.slice(0, MOST_NAMED_RANGES);
    const more = entries.length - named.length;
    const accept = () => {
      dropQuestion();
      sendApply(digest);
    };
    return [
      el('p', '', ...named.flatMap((entry, index) => [index ? ', ' : '', el('code', '', entry)]),
        more > 0 ? ` ${t('andMore', { n: more })}` : ''),
      el('div', 'actions',
        button('', 'allowlist-apply-wide', accept, t('applyWide')),
        button('', 'allowlist-apply-not', dropQuestion, t('applyNot')))
    ];
  }

  function applyResult({ sessions, others, over }, isOld) {
    return [
      sessions.length ? el('ul', 'plain-list', ...sessions.map(applyItem)) : null,
      over && others ? el('p', 'note', t('applyOthers', { n: others })) : null,
      isOld ? el('p', 'warn', t('applyChanged')) : null
    ];
  }

  function applyItem({ name, outcome, entries, left, left_count: leftCount }) {
    const words = fill(lookUp(panel.table('applyOutcomes'), outcome), { n: entries });
    const more = leftCount - left.length;
    const names = `${left.join(', ')}${more > 0 ? ` ${t('andMore', { n: more })}` : ''}`;
    return el('li', '',
      el('code', '', name), ' · ', el('span', lookUp(OUTCOME_CLASSES, outcome, 'bad'), words),
      leftCount ? el('div', 'warn', t('applyLeft', { names })) : null);
  }

  // The state has no lines of the file, so the page reads it first to ask about the wide ranges in it.
  function pressApply() {
    const { allowlist: { digest }, allowlist_apply: run } = panel.state();
    Object.assign(applying, { isReading: true, asking: null, code: '', runBefore: run && run.started });
    panel.read('/api/allowlist', (code, answer) => {
      applying.isReading = false;
      const entries = code ? [] : wideEntries(answer.problems);
      if (code) applying.code = code === 'forbidden' ? '' : code;
      else if (answer.digest !== digest) applying.code = 'allowlist-changed';
      else if (entries.length) applying.asking = { digest, entries };
      else sendApply(digest);
    });
    panel.redraw();
  }

  // One entry can have both warnings.
  function wideEntries(problems) {
    const lines = problems.filter(({ code }) => RANGE_WARNINGS.includes(code)).map(({ text }) => text);
    return [...new Set(lines.map((text) => text.split('#')[0].trim()))];
  }

  // The pressed button goes with the question, so the focus goes back to the one that asked.
  function dropQuestion() {
    applying.asking = null;
    panel.redraw();
    nodeByFocusKey(nodes.applyControls, 'allowlist-apply').focus({ preventScroll: true });
  }

  function sendApply(digest) {
    const isSent = panel.write('allowlist-apply', '/api/allowlist/apply', { digest }, (code) => {
      applying.code = code === 'forbidden' ? '' : code;
    });
    applying.code = isSent ? '' : 'busy';
    panel.redraw();
  }

  // With the year: such a list can stay as it is for a long time.
  function dateAndTime(isoTime) {
    return new Intl.DateTimeFormat(panel.language(), { dateStyle: 'medium', timeStyle: 'short' })
      .format(new Date(isoTime));
  }

  function reasonText(reason) {
    return withCode(lookUp(panel.table('allowlistReasons'), reason));
  }

  // `...` in a text of this script is code.
  function withCode(text) {
    return text.split('`').map((piece, index) => index % 2 ? el('code', '', piece) : piece);
  }

  // The dialog and its fields stay the same nodes for the whole life of the page, so no new state and no change of the
  // language can take the text or the caret away.
  function editorNodes() {
    const title = el('h2');
    const file = el('div');
    const address = field('input', 'allowlist-address');
    address.type = 'text';
    address.autocomplete = 'off';
    address.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' && !event.isComposing) addAddress();
    });
    const group = field('select', 'allowlist-group');
    const add = button('', 'allowlist-add', addAddress);
    const adder = el('div', 'allowlist-adder', address, group, add);
    const text = field('textarea', 'allowlist-text');
    text.rows = 16;
    text.wrap = 'off';
    text.addEventListener('input', textChanged);
    const check = button('primary', 'allowlist-check', sendCheck);
    const save = button('primary', 'allowlist-save', sendSave);
    const close = button('', 'allowlist-close', leaveEditor);
    const question = el('div', 'allowlist-question');
    const message = el('p');
    message.setAttribute('role', 'status');
    message.setAttribute('aria-live', 'polite');
    const result = el('div', 'allowlist-result');
    const dialog = el('dialog', 'allowlist-dialog', title, file, adder, text,
      el('div', 'actions', check, save, close), question, message, result);
    dialog.addEventListener('cancel', (event) => {
      event.preventDefault();
      leaveEditor();
    });
    // A browser may close a dialog on a second Escape whatever `cancel` says.
    dialog.addEventListener('close', () => {
      if (!hasUnsavedText()) return;
      dialog.showModal();
      leaveEditor();
    });
    return { dialog, title, file, adder, address, group, add, text, check, save, close, question, message, result };
  }

  function field(tag, focusKey) {
    const node = el(tag);
    node.dataset.focusKey = focusKey;
    node.spellcheck = false;
    return node;
  }

  function openEditor() {
    startEditor();
    const { opening } = editor;
    nodes.dialog.showModal();
    panel.read('/api/allowlist', (code, answer) => {
      if (opening !== editor.opening) return;
      if (code) {
        editor.message = { code };
        return;
      }
      editor.file = answer;
      nodes.text.value = answer.text === null ? '' : answer.text;
      showEditor();
      // A browser puts the caret at the end of a new text, and the focus scrolls to the caret.
      nodes.text.setSelectionRange(0, 0);
      nodes.text.focus({ preventScroll: true });
      nodes.text.scrollTop = 0;
      nodes.dialog.scrollTop = 0;
    });
    panel.redraw();
  }

  function closeEditor() {
    startEditor();
    nodes.dialog.close();
    panel.redraw();
    // The block can have a new button since the dialog was opened, and then the browser does not find the old one.
    nodeByFocusKey(nodes.allowlist, 'allowlist-open')?.focus();
  }

  function startEditor() {
    Object.assign(editor, {
      opening: editor.opening + 1,
      file: null,
      checked: null,
      saving: null,
      unsure: null,
      headings: [],
      message: null,
      isAsking: false
    });
    nodes.text.value = '';
    nodes.address.value = '';
    nodes.group.value = '';
  }

  // The file can get the text of a save without an answer at any moment, so a field that is back at the old text counts.
  function hasUnsavedText() {
    const { file, saving, unsure } = editor;
    if (!file || file.reason) return false;
    return [file.text, saving, unsure].some((text) => text !== null && text !== nodes.text.value);
  }

  function leaveEditor() {
    if (!hasUnsavedText()) {
      closeEditor();
      return;
    }
    editor.isAsking = true;
    panel.redraw();
    nodeByFocusKey(nodes.question, 'allowlist-keep').focus();
  }

  function keepEditing() {
    editor.isAsking = false;
    panel.redraw();
    nodes.text.focus();
  }

  function textChanged() {
    editor.edits += 1;
    Object.assign(editor, { checked: null, message: null, isAsking: false });
    panel.redraw();
  }

  // Puts a line into the text and saves nothing. Whether it is an address, the panel says at the check.
  function addAddress() {
    const line = nodes.address.value.trim();
    const isLost = nodes.group.value === LOST_PLACE;
    if (!line || isLost) {
      editor.message = { key: line ? 'placeMissing' : 'addressMissing', isBad: true };
      panel.redraw();
      return;
    }
    const lines = nodes.text.value.split('\n');
    const index = endOfPlace(lines, chosenHeading());
    lines.splice(index, 0, line);
    nodes.text.value = lines.join('\n');
    nodes.address.value = '';
    textChanged();
    editor.message = { key: 'addressAdded' };
    panel.redraw();
    nodes.address.focus();
    scrollToLine(index + 1);
  }

  // The index after the last filled line under the heading, or of the whole text without one.
  function endOfPlace(lines, heading) {
    const start = heading ? heading.number : 0;
    const next = heading && editor.headings.find(({ number }) => number > heading.number);
    let end = next ? next.number - 1 : lines.length;
    while (end > start && !lines[end - 1].trim()) end -= 1;
    return end;
  }

  function chosenHeading() {
    return editor.headings.find(({ number }) => String(number) === nodes.group.value) || null;
  }

  function headingsOf(text) {
    return text.split('\n').flatMap((line, index) => {
      const match = HEADING.exec(line);
      return match ? [{ title: match[1], line, number: index + 1 }] : [];
    });
  }

  // The chosen heading in a text that has changed: one with the same words. Of several equal ones it is the one in the
  // same place among them, and none when their number has changed: a guess could open the host in another group.
  function sameHeading(chosen, before, now) {
    const [old, found] = [before, now].map((headings) => headings.filter(({ line }) => line === chosen.line));
    return old.length === found.length ? found[old.indexOf(chosen)] : null;
  }

  function scrollToLine(number) {
    const { text } = nodes;
    const count = text.value.split('\n').length;
    text.scrollTop = text.scrollHeight * (number - 1) / count - text.clientHeight / 2;
    text.scrollLeft = 0;
  }

  function selectLine(number) {
    const lines = nodes.text.value.split('\n');
    const start = lines.slice(0, number - 1).reduce((length, line) => length + line.length + 1, 0);
    nodes.text.setSelectionRange(start, start + lines[number - 1].length);
    goTo(nodes.text, 'nearest');
    scrollToLine(number);
  }

  // Returns whether the request is on its way. When it is not, the dialog keeps its state and says why.
  function send(focusKey, path, body, onDone) {
    const isSent = panel.write(focusKey, path, body, onDone);
    if (!isSent) editor.message = { code: 'busy' };
    return isSent;
  }

  function sendCheck() {
    const { opening, edits, file } = editor;
    const text = nodes.text.value;
    const isSent = send('allowlist-check', '/api/allowlist/check', { text, digest: file.digest }, (code, answer) => {
      if (opening !== editor.opening || edits !== editor.edits) return;
      if (code) editor.message = { code };
      else editor.checked = { text, answer };
    });
    if (isSent) Object.assign(editor, { checked: null, message: null, isAsking: false });
    panel.redraw();
  }

  // Sends the text that was checked and not the field: what the owner read under the check is what is written.
  function sendSave() {
    if (!canSave()) return;
    const { opening, file, checked: { text, answer: { problems } } } = editor;
    const isSent = send('allowlist-save', '/api/allowlist/save', { text, digest: file.digest }, (code, answer) => {
      if (opening !== editor.opening) return;
      if (code === 'no-answer') {
        readAfterSave(text);
        return;
      }
      endSave(code ? null : { text, digest: answer.digest, problems },
        code ? { code } : { key: 'savedCopy', values: { path: answer.copy } });
    });
    if (isSent) Object.assign(editor, { saving: text, message: null });
    panel.redraw();
  }

  // The answer to a save got lost, and only the file can say whether the text is in it.
  function readAfterSave(text) {
    const { opening } = editor;
    editor.message = { key: 'readingAgain' };
    panel.read('/api/allowlist', (code, answer) => {
      if (opening !== editor.opening) return;
      if (!code && answer.text === text) {
        endSave({ text, digest: answer.digest, problems: answer.problems }, { key: 'savedNoAnswer' });
      } else {
        editor.unsure = text;
        endSave(null, { key: 'saveUnknown', isBad: true });
      }
    });
  }

  // `saved` is {text, digest, problems} of the file when it holds the sent text now. The field can have a newer text.
  function endSave(saved, message) {
    Object.assign(editor, { saving: null, checked: null, message });
    if (!saved) return;
    editor.unsure = null;
    editor.file = { ...editor.file, ...saved };
    if (!hasUnsavedText()) editor.isAsking = false;
    if (!editor.isAsking) nodes.text.focus({ preventScroll: true });
  }

  function canSave() {
    return Boolean(editor.checked && editor.checked.answer.can_save) && canSend();
  }

  function canSend() {
    return panel.hasAccess() && editor.saving === null;
  }

  function showEditor() {
    const { file, isAsking } = editor;
    const isEditable = Boolean(file) && !file.reason;
    showEditorTexts();
    renderWhenChanged(nodes.file, file && [file.path, file.copies, file.reason], () => file ? fileParts(file) : []);
    nodes.adder.hidden = !isEditable;
    showPlaces(isEditable ? headingsOf(nodes.text.value) : []);
    nodes.text.hidden = !file || file.text === null;
    nodes.text.readOnly = !isEditable;
    nodes.check.hidden = !isEditable;
    nodes.save.hidden = !isEditable;
    nodes.check.disabled = !canSend();
    nodes.save.disabled = !canSave();
    const question = isAsking ? t(questionKey()) : '';
    renderWhenChanged(nodes.question, question, () => question ? questionParts(question) : []);
    const { text, isBad } = editorMessage();
    renderWhenChanged(nodes.message, text, () => withCode(text));
    nodes.message.className = isBad ? 'bad' : '';
    showResult();
  }

  function showEditorTexts() {
    setText(nodes.title, t('allowlistTitle'));
    nodes.dialog.setAttribute('aria-label', t('allowlistTitle'));
    nodes.address.placeholder = t('addressHint');
    nodes.address.setAttribute('aria-label', t('address'));
    nodes.group.setAttribute('aria-label', t('addressGroup'));
    nodes.text.setAttribute('aria-label', t('allowlistText'));
    setText(nodes.add, t('add'));
    setText(nodes.check, t('check'));
    setText(nodes.save, t('save'));
    setText(nodes.close, t('close'));
  }

  function fileParts({ path, copies, reason }) {
    return [
      el('p', '', el('code', '', path)),
      el('p', 'note', t(reason ? 'allowlistCountsNew' : 'allowlistCounts')),
      reason ? el('p', 'callout warn', ...reasonText(reason)) : null,
      REASONS_FOR_A_COPY.includes(reason) ? el('p', 'note', ...withCode(t('allowlistOwnFile'))) : null,
      reason ? null : el('p', 'note', t('allowlistCopies'), ' ', el('code', '', copies))
    ];
  }

  // The headings of the text as it is now. New options take the choice of the owner away, so it is set again. When its
  // heading cannot be told any more, the owner has to choose again: the end of the file would be a silent change.
  function showPlaces(headings) {
    const chosen = chosenHeading();
    const shown = headings.slice(0, MOST_SHOWN_ITEMS);
    const same = chosen && sameHeading(chosen, editor.headings, headings);
    const kept = shown.includes(same) ? same : null;
    const isLost = nodes.group.value === LOST_PLACE || (chosen !== null && !kept);
    renderWhenChanged(nodes.group, [shown, headings.length, isLost], () => [
      isLost ? groupOption(t('placeLost'), LOST_PLACE) : null,
      groupOption(t('endOfFile'), ''),
      ...placeOptions(shown),
      headings.length > shown.length ? groupOption(notShown(headings.length), 'more', true) : null
    ]);
    nodes.group.value = isLost ? LOST_PLACE : kept ? String(kept.number) : '';
    editor.headings = headings;
  }

  // Headings with the same title are told apart by their line.
  function placeOptions(headings) {
    const isRepeated = (title) => headings.filter((heading) => heading.title === title).length > 1;
    return headings.map(({ title, number }) =>
      groupOption(isRepeated(title) ? t('placeWithLine', { title, n: number }) : title, String(number)));
  }

  function groupOption(title, value, isDisabled = false) {
    const option = el('option', '', title);
    option.value = value;
    option.disabled = isDisabled;
    return option;
  }

  function questionKey() {
    if (editor.saving !== null) return 'unsavedSaving';
    return editor.unsure !== null && editor.unsure !== nodes.text.value ? 'unsavedUnsure' : 'unsaved';
  }

  function questionParts(question) {
    return [
      el('p', 'warn', question),
      button('', 'allowlist-keep', keepEditing, t('keepEditing')),
      button('', 'allowlist-discard', closeEditor, t('discard'))
    ];
  }

  function editorMessage() {
    if (panel.hasAccess()) return ownMessage();
    return { text: [t('noAccess'), editor.message ? ownMessage().text : ''].filter(Boolean).join(' '), isBad: true };
  }

  function ownMessage() {
    const { message, checked, file } = editor;
    if (message && message.code) return { text: errorText(message.code), isBad: true };
    if (message) return { text: t(message.key, message.values), isBad: message.isBad };
    if (!file) return { text: t('loading') };
    if (editor.saving !== null) return { text: t('savingNow') };
    if (!checked) return { text: '' };
    if (checked.text === file.text) return { text: t('checkedSame') };
    return checked.answer.can_save ? { text: t('checkedGood') } : { text: t('checkedBad'), isBad: true };
  }

  function errorText(code) {
    const known = lookUp(panel.table('allowlistErrors'), code, null);
    return known || lookUp(panel.table('errors'), code, t('failed', { code }));
  }

  // The changes stand before the warnings: a long list can have many of those. Without a check, and while the field has
  // the text of the file, the warnings are those of the file.
  function showResult() {
    const { checked, file } = editor;
    const isTextOfFile = file && (file.reason || nodes.text.value === file.text);
    const { problems = [], changes = null, end_changed: endChanged, lines_on: linesOn } = checked
      ? checked.answer
      : isTextOfFile ? file : {};
    const errors = shownItems(problems.filter(({ level }) => level === 'error'));
    const warnings = shownItems(problems.filter(({ level }) => level !== 'error'));
    const shownChanges = changes && shownItems(changes);
    renderWhenChanged(nodes.result, [errors, warnings, shownChanges, endChanged, linesOn], () => [
      ...problemParts('errorsTitle', 'errors', errors),
      ...(shownChanges ? changeParts(shownChanges, endChanged, linesOn) : []),
      ...problemParts('warningsTitle', 'warnings', warnings)
    ]);
  }

  function shownItems(items) {
    return { count: items.length, items: items.slice(0, MOST_SHOWN_ITEMS) };
  }

  function notShown(count) {
    return count > MOST_SHOWN_ITEMS ? t('notShown', { n: count - MOST_SHOWN_ITEMS }) : '';
  }

  function itemList(className, { count, items }, itemNode) {
    const more = notShown(count);
    return el('ul', `plain-list ${className}`, ...items.map(itemNode), more ? el('li', 'note', more) : null);
  }

  function problemParts(title, kind, problems) {
    if (!problems.count) return [];
    return [
      el('h3', '', t(title, { n: problems.count })),
      itemList(`allowlist-${kind}`, problems, (problem, index) => problemItem(problem, `${kind}-${index}`))
    ];
  }

  function problemItem({ line, level, code, text, value, other_line: other }, key) {
    const rule = fill(lookUp(panel.table('allowlistRules'), code), { other });
    const isError = level === 'error';
    return el('li', '',
      el('strong', isError ? 'bad' : 'warn', t(isError ? 'problemError' : 'problemWarning')),
      line === null ? null : ' · ',
      line === null ? null : lineButton(key, line, t('problemLine', { n: line })),
      text ? el('code', '', text) : null,
      el('div', '', ...withCode(rule)),
      value ? el('div', '', t('filterReads'), ' ', el('code', '', value)) : null);
  }

  // What names a line of the text in the field leads to it. The text cannot be another one: an edit drops the result.
  function lineButton(key, line, label) {
    return button('link', `allowlist-line-${key}`, () => selectLine(line), label);
  }

  function changeParts(changes, endChanged, linesOn) {
    return [
      el('h3', '', t('changesTitle', { n: changes.count })),
      changes.count ? itemList('allowlist-changes', changes, changeItem) : el('p', '', t('changesNone')),
      endChanged ? el('p', '', t('endChanged')) : null,
      el('p', 'note', t('linesOnAfter', { n: linesOn }))
    ];
  }

  function changeItem({ sign, line, text }, index) {
    return el('li', '',
      sign === 'added'
        ? el('span', 'ok', '+ ', lineButton(`change-${index}`, line, t('changedLine', { n: line })))
        : el('span', 'bad', `− ${t('changedLine', { n: line })}`), ' ',
      text ? el('code', '', text) : el('span', 'note', t('emptyLine')));
  }

  // The only part that another part of the page asks for is 'notices'.
  function open() {
    goTo(nodes.noticesTitle);
  }

  devenvPanel.registerTab({ id: 'addons', strings: STRINGS, count: countNotices, render, open });
})();
