import { ChangeEvent, useEffect, useState } from 'react'
import { isLocal } from '../../session'
import { Graph, Lesson, Pk } from '../../types'
import { useJournal } from '../../useJournal'
import { fetchPost, formatDate } from '../../utils'
import { Attachments } from './Attachments'
import { InputCheckbox, InputText, Label } from './DialogFields'

export function DialogBigGraph({ lesson, graphPk }: { lesson: Lesson, graphPk: Pk }) {
    const { allGraphs, setAllGraphs } = useJournal()
    const graph = allGraphs[graphPk]

    function update(change: (current: Graph['fields']) => Partial<Graph['fields']>) {
        setAllGraphs(current => current[graphPk] ? {
            ...current,
            [graphPk]: { ...current[graphPk], ...change(current[graphPk]) },
        } : current)
    }

    async function saveLabel(event: ChangeEvent<HTMLTextAreaElement>) {
        const input = event.currentTarget
        const raw = input.value.trim()
        const value = raw === 'ИКР' ? 'ИК/Р' : raw
        input.value = value || graph.label
        if (!value) return
        if (value === graph.label) return
        try {
            await fetchPost('update_graph_label', { lesson_pk: lesson.pk, graph_pk: graphPk, value })
        } catch {
            if (input.value === value) input.value = graph.label
            return
        }
        update(() => ({ label: value }))
    }

    return <>
        <Label label={formatDate(lesson.fields.date)} />
        <InputText label="Название графы" defaultValue={graph.label} maxLength={8} important onBlur={saveLabel} />
        {isLocal() && <Analysis lesson={lesson.pk} graph={graphPk}
            protect={value => update(() => ({ analysis_protected: value }))} />}
        <Attachments
            kind="graph"
            pk={graphPk}
            ids={graph.files_pk}
            update={change => update(fields => ({ files_pk: change(fields.files_pk) }))}
        />
    </>
}

interface AnalysisState {
    included: boolean
    topics: string[]
    selected: string[]
    notice: string
    version: string
}

function Analysis({ lesson, graph, protect }: { lesson: Pk, graph: Pk, protect: (value: boolean) => void }) {
    const [state, setState] = useState<AnalysisState>()
    const [busy, setBusy] = useState(false)
    const [failed, setFailed] = useState(false)
    useEffect(() => {
        fetchPost<AnalysisState>('graph_analysis', { lesson_pk: lesson, graph_pk: graph })
            .then(setState, () => setFailed(true))
    }, [lesson, graph])
    if (failed) return <div role="alert">Не удалось обновить анализ. Откройте графу заново.</div>
    if (!state) return null

    async function save(change: { included: boolean } | { selected: string[] }) {
        if (busy) return
        setBusy(true)
        try {
            const result = await fetchPost<AnalysisState>('graph_analysis', {
                lesson_pk: lesson, graph_pk: graph, version: state?.version, ...change,
            })
            setState(result)
            protect(result.included || !!result.selected.length)
        } catch { setFailed(true) } finally { setBusy(false) }
    }

    const selected = state.selected.filter(t => state.topics.includes(t))
    return <div aria-busy={busy} className="analysis-topics">
        <InputCheckbox text="Учитывать в анализе контрольных работ" checked={state.included}
            onClick={() => save({ included: !state.included })} />
        {state.included && <>
            <Label label="Проблемные темы" />
            {state.notice || (!state.topics.length && 'Нет заполненных тем по программе.')}
            {!selected.length && <div>Проблемные темы не заполнены.</div>}
            {selected.length !== state.selected.length && <div role="alert">Темы изменились. Проверьте выбор.</div>}
            {state.topics.map(topic => <InputCheckbox key={topic} text={topic} checked={selected.includes(topic)}
                onClick={() => save({ selected: selected.includes(topic)
                    ? selected.filter(t => t !== topic) : [...selected, topic] })} />)}
        </>}
    </div>
}
