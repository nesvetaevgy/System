import { ChangeEvent, MouseEvent } from 'react'
import { File, Pk } from '../../types'
import { useJournal } from '../../useJournal'
import { fetchPost } from '../../utils'
import { InputFiles } from './DialogFields'

export function Attachments({ kind, pk, ids, update }: {
    kind: 'graph' | 'lesson'
    pk: Pk
    ids: Pk[]
    update: (change: (current: Pk[]) => Pk[]) => void
}) {
    const { allFiles, setAllFiles } = useJournal()

    async function upload(event: ChangeEvent<HTMLInputElement>) {
        const files = event.currentTarget.files
        if (!files?.length) return
        const data = new FormData()
        data.append(`${kind}_pk`, String(pk))
        Array.from(files).forEach((file, index) => data.append(`file_${index}`, file))
        event.currentTarget.value = ''
        const added = await fetchPost<File[]>(`upload_${kind}_files`, data)
        setAllFiles(current => {
            const next = { ...current }
            for (const file of added) next[file.pk] = file.fields
            return next
        })
        update(current => [...current, ...added.map(file => file.pk)])
    }

    async function remove(event: MouseEvent<SVGElement>) {
        event.stopPropagation()
        const id = Number(event.currentTarget.dataset.pk)
        await fetchPost(`delete_${kind}_file`, { file_pk: id })
        update(current => current.filter(filePk => filePk !== id))
        setAllFiles(current => {
            const next = { ...current }
            delete next[id]
            return next
        })
    }

    return <InputFiles
        allFiles={allFiles}
        filesPk={ids}
        onChange={upload}
        fileDeleteOnClick={remove}
    />
}
