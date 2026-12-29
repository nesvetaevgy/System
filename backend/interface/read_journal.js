(discover) => {
    // Read rendered journal cells only. Never read form values, storage or scripts.
    const empty = {tables: [], links: []}
    function homework(cell) {
        if (!cell) return {}
        const plain = value => value.replace(/[\u061c\u200b\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]/g, '').trim()
        const add = /^\+\s*ДЗ\s+к\s+след(?:\.|ующему)\s*уроку$/i
        const links = Array.from(cell.querySelectorAll('a[href]'))
            .filter(a => !/\/homework\/?$/i.test(a.pathname) && !add.test(plain(a.textContent))).slice(0, 10)
        const attachments = links.map(a => ({url: a.href, name:
            [a.download, a.title, text(a)].find(name => /\.\w{2,5}$/.test(name))
                ?.replace(/\s+(\.\w{2,5})$/, '$1') || ''}))
        const copy = cell.cloneNode(true)
        let control = false
        copy.querySelectorAll('script,style,template,[hidden]').forEach(node => node.remove())
        // Inspect whole controls before flattening nested spans, icons and bidi isolates.
        for (const node of copy.querySelectorAll('*')) {
            if (!copy.contains(node)) continue
            if (add.test(plain(node.textContent))) {
                control = true
                node.remove()
            } else if (node.matches('button,[role=button],input,select,textarea,svg')) {
                node.remove()
            } else if (node.matches('a') && !/\/homework\/?$/i.test(node.pathname)) {
                node.remove()
            } else if (node.matches('br')) node.replaceWith('\n')
        }
        const task = plain(copy.textContent).replace(/\+\s*ДЗ\s+к\s+след(?:\.|ующему)\s*уроку$/i, () => {
            control = true
            return ''
        }).split(/\r?\n/).filter(line => {
            if (!add.test(line.trim())) return true
            control = true
            return false
        }).join('\n').trim().slice(0, 4000)
        return task || attachments.length ? {task, attachments} : control ? {emptyHomework: true} : {}
    }
    if (location.protocol !== 'https:' || !/(^|\.)dnevnik\.ru$/.test(location.hostname)) return empty
    const visible = node => node.getClientRects().length && getComputedStyle(node).visibility !== 'hidden'
    if (Array.from(document.querySelectorAll('input[type=password]')).some(visible)) return empty
    const text = node => (node?.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 180)
    const links = discover ? Array.from(document.querySelectorAll('a[href]'))
        .filter(a => visible(a) && !a.hasAttribute('download'))
        .map(a => a.href.split('#')[0]).slice(0, 150) : []
    const headings = Array.from(document.querySelectorAll('h1,h2,.breadcrumbs,[aria-current=page],select'))
        .filter(visible).map(node => text(node.selectedOptions?.[0] || node)).filter(Boolean)
    const heading = headings.join(' · ') || document.title
    const groupPattern = /(?:^|[^\d])((?:1[01]|[1-9])\s*[-–]?\s*["«]?[А-ЯЁA-Z])(?=["»\s.,·:()\-]|$)/iu
    const months = ['янв','фев','мар','апр','май','июн','июл','авг','сен','окт','ноя','дек']
    const year = heading.match(/(20\d{2})\s*[–/-]\s*(?:20)?\d\d/)
    const now = new Date()
    const schoolYear = year ? Number(year[1]) : now.getFullYear() - (now.getMonth() < 7 ? 1 : 0)

    function parseDate(value) {
        const iso = value.match(/\b(20\d{2})-(\d\d)-(\d\d)\b/)
        if (iso) return iso[0]
        const numeric = value.match(/(?:^|\D)([0-3]?\d)[./]([01]?\d)(?:[./](\d{4}|\d{2}))?(?!\d)/)
        const month = months.findIndex(m => value.toLowerCase().replace('мая','май').includes(m)) + 1
        const day = Number(numeric?.[1] || value.match(/(?:^|\s)([0-3]?\d)(?:\s|$)/)?.[1])
        const m = Number(numeric?.[2] || month)
        if (!day || !m || day > 31 || m > 12) return ''
        const y = Number(numeric?.[3] || value.match(/\b20\d\d\b/)?.[0]) || schoolYear + (m < 8 ? 1 : 0)
        return `${y < 100 ? 2000+y : y}-${String(m).padStart(2,'0')}-${String(day).padStart(2,'0')}`
    }

    function grid(table) {
        const rows = table.rows ? Array.from(table.rows) : Array.from(table.querySelectorAll('[role=row]'))
        const result = []
        rows.filter(visible).slice(0, 180).forEach((row, i) => {
            const cells = row.cells || row.querySelectorAll('[role=gridcell],[role=columnheader],[role=rowheader]')
            let col = 0
            result[i] ||= []
            for (const cell of Array.from(cells).filter(visible).slice(0, 300)) {
                while (result[i][col]) col++
                for (let r = i; r < i + Math.min(cell.rowSpan || 1, 20); r++) {
                    result[r] ||= []
                    for (let c = col; c < col + Math.min(cell.colSpan || 1, 300); c++) result[r][c] = cell
                }
            }
        })
        return result
    }

    const namePattern = /^[А-ЯЁA-Z][а-яёa-z-]+(?:\s+[А-ЯЁA-Z][а-яёa-z.-]*){1,3}$/u
    const nameHeader = /фамили|ученик|учащи|обучающ|ф\.?\s*и\.?\s*о\.?/i
    const themeLabel = /(?:^|[\s·|])тема(?:\s+(?:урока|занятия|по программе))?\s*[:–—-]\s*/i
    // Drop standalone controls at the edges, keeping expressions and names like C++.
    const topicText = value => value.trim().replace(/^\+(?:\s+|$)|\s+\+$/g, '').trim()
    const cleanTheme = value => topicText(value).split(/\r?\n|\s*\|\s*|(?:домашнее задание|д\/з|вид работы)\s*:/i)[0]
        .replace(/\s+/g, ' ').trim()
    function headerTheme(cell) {
        const node = cell.querySelector('[data-lesson-theme],[data-theme],[data-topic],.lesson-theme,.lesson-topic')
        for (const el of [cell, node].filter(Boolean)) {
            const value = el.dataset.lessonTheme || el.dataset.theme || el.dataset.topic
            if (value) return cleanTheme(value.replace(themeLabel, ''))
        }
        if (node && visible(node)) return cleanTheme(node.innerText.replace(themeLabel, ''))
        for (const value of [cell.title, cell.querySelector('[title]')?.title,
            cell.getAttribute('aria-label'), cell.innerText]) {
            const label = value?.match(themeLabel)
            if (label) return cleanTheme(value.slice(label.index + label[0].length))
        }
        return ''
    }
    const headerText = cell => {
        const date = cell.dataset.date || cell.querySelector('time')?.dateTime || ''
        const hint = cell.title || cell.querySelector('[title]')?.title || ''
        const theme = headerTheme(cell)
        const strip = value => value.split(themeLabel)[0].replace(theme, '').trim()
        return `${date} ${strip(text(cell))} ${strip(hint)}`.trim()
    }
    const tables = []
    let complete = false
    let names = []
    for (const table of Array.from(document.querySelectorAll('table,[role=grid]')).filter(visible)) {
        if (table.closest('[aria-busy=true]')) continue
        const rows = grid(table)
        if (rows.length < 2) continue
        const caption = text(table.caption)
        const title = caption || heading
        const group = `${title} ${heading}`.match(groupPattern)?.[1]?.replace(/[-–"«\s]/g, '') || ''
        const subject = text(document.querySelector('select[id*="subject" i] option:checked, select[name*="subject" i] option:checked'))
            || (caption ? `${caption} · ${heading}` : heading).slice(0, 220)
        // A dated lesson plan can supply topics separately from the grade grid.
        const dateCol = rows[0].findIndex(cell => /^дата(?:\s|$)/i.test(text(cell)))
        const topicCol = rows[0].findIndex(cell => /^тема(?:\s|$)/i.test(text(cell)))
        const taskCol = rows[0].findIndex(cell => /^(домашн|д\s*\/\s*з)/i.test(text(cell)))
        if (dateCol >= 0 && (topicCol >= 0 || taskCol >= 0)) {
            const lessons = []
            for (const row of rows.slice(1)) {
                const date = row[dateCol] && parseDate(headerText(row[dateCol]))
                const theme = topicText(text(row[topicCol]))
                const task = homework(row[taskCol])
                if (date && (theme || task.attachments)) lessons.push({date, theme, ...task, label: '', rows: []})
            }
            if (lessons.length) tables.push({group, subject, lessons})
            continue
        }
        let nameCol = -1
        let start = -1
        for (let i = 0; i < rows.length; i++) {
            const row = rows[i]
            const header = row.findIndex(cell => nameHeader.test(text(cell)))
            if (header >= 0) { nameCol = header; continue }
            const index = nameCol >= 0 ? nameCol : row.slice(0, 3).findIndex(cell =>
                cell && cell.tagName !== 'TH' && namePattern.test(text(cell)))
            if (index >= 0 && text(row[index]) && /[а-яёa-z]/i.test(text(row[index]))) {
                nameCol = index
                start = i
                break
            }
        }
        const split = start === -1 && names.length && rows.length > names.length
        if (split) start = rows.length - names.length
        if (start < 1) continue
        const headers = rows.slice(0, start)
        const body = rows.slice(start)
        if (!split) {
            names = body.map(row => text(row[nameCol]))
            const total = Number(table.getAttribute('aria-rowcount'))
            complete = rows.length < 180 && total >= 0 && total <= rows.length &&
                !table.querySelector('tbody tr[hidden],tbody tr[aria-hidden=true]') &&
                !table.parentElement?.querySelector('.pagination, .pager, [aria-label*="страниц" i]') &&
                names.every(name => name && !nameHeader.test(name) && !/^(итого|средн)/i.test(name))
        }
        const lessons = []
        const width = Math.max(...headers.map(row => row.length))
        for (let col = 0; col < width; col++) {
            if (col === nameCol) continue
            const cells = [...new Set(headers.map(row => row[col]).filter(Boolean))]
            const parts = cells.map(headerText)
            // A merged work heading can span multiple dates. Do not copy its work type to the next day.
            const label = parts.map((part, i) => {
                const cell = cells[i]
                const shared = col > 0 && headers.some(row => row[col - 1] === cell)
                return shared && !parseDate(part) && /ик\/?р|итогов.*контрол/i.test(part) ? '' : part
            }).filter(Boolean).join(' · ')
            if (/средн|процент|итог(?!ов.*контрол)/i.test(parts.at(-1) || '')) continue
            const dateIndex = parts.findIndex(part => parseDate(part))
            const date = (dateIndex >= 0 && parseDate(parts[dateIndex])) || parseDate(parts.join(' '))
                || (/оценк|отметк|посещаем|присутств/i.test(label) && parseDate(title))
            if (!date) continue
            const entries = []
            body.forEach((row, i) => {
                const cell = row[col]
                const name = names[i]
                if (!name || !cell || nameHeader.test(name) || /^(итого|средн)/i.test(name)) return
                const raw = text(cell.querySelector('option:checked')) || text(cell) || cell.getAttribute('aria-label') || ''
                const value = raw.replace(/([нпбдо])(?=[1-5])|([1-5])(?=[нпбдо])/gi, '$1$2 ')
                const hint = cell.title || cell.querySelector('[title]')?.title || ''
                const status = (value || hint).match(/(?:^|[\s,;])([нпбдо-]|болел[аи]?|отсутствовал[аи]?|опоздал[аи]?|пропуск)(?=$|[\s,;])/i)
                const marks = value.match(/(?:^|[\s,/;])(?:[1-5][+-]?|н\/а|зач[её]т)(?=$|[\s,/;])/gi)
                if (!status && !marks) return
                entries.push({name, marks: marks?.map(mark => mark.replace(/^[\s,/;]+/, '')) || [],
                    attendance: status && !marks ? status[1] : ''})
            })
            // Keep every work type separate, including headers spanning several columns.
            const themes = [...new Set(cells.map(headerTheme).filter(Boolean))]
            const task = cells.map(cell => cell.querySelector('[data-homework], .homework')).find(Boolean)
            lessons.push({date, ...homework(task), label: label.slice(0, 180), rows: entries,
                theme: themes.length === 1 ? themes[0].slice(0, 180) : undefined})
        }
        if (lessons.length) {
            tables.push({group, subject, lessons, roster: complete && names.length === body.length ? names : undefined})
            names = []
            complete = false
        }
    }
    return {tables, links}
}
