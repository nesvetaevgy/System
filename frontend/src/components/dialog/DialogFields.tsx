import { ChangeEventHandler, MouseEventHandler, ReactElement, ReactNode, useLayoutEffect, useRef } from 'react'
import { Files, Pk } from '../../types'
import { IconAttachment } from '../icon/Icon'

export function List(props: {
    element: ReactElement
}) {
    return <div className="list">
        {props.element}
    </div>
}

export function Label(props: {
    label: string
}) {
    return <div className="label">
        {props.label}
    </div>
}

export function InputText(props: {
    defaultValue: string
    label?: string
    placeholder?: string
    maxLength?: number
    title?: boolean
    important?: boolean
    rows?: number
    onBlur: ChangeEventHandler<HTMLTextAreaElement>
}) {
    const ref = useRef<HTMLTextAreaElement>(null)
    useLayoutEffect(() => {
        const field = ref.current
        if (!field || !props.rows || window.CSS?.supports?.('field-sizing', 'content')) return
        const resize = () => {
            field.style.height = 'auto'
            field.style.height = field.scrollHeight + 'px'
        }
        resize()
        field.addEventListener('input', resize)
        window.addEventListener('resize', resize)
        return () => {
            field.removeEventListener('input', resize)
            window.removeEventListener('resize', resize)
        }
    }, [props.rows])
    const classes = [
        'input-text',
        props.title && 'title',
        props.important && 'important',
    ].filter(Boolean).join(' ')

    return <textarea
        ref={ref}
        className={classes}
        rows={props.rows ?? 2}
        aria-label={props.label ?? props.placeholder}
        defaultValue={props.defaultValue}
        placeholder={props.placeholder}
        maxLength={props.maxLength}
        onBlur={props.onBlur}
    />
}

function CheckboxText({ icon, children }: { icon: ReactElement, children: ReactNode }) {
    return <>
        {icon}
        <span className="selector-text">{children}</span>
    </>
}

export function InputCheckbox(props: {
    className?: string
    text: string
    description?: string
    checked?: boolean
    onClick?: MouseEventHandler<HTMLButtonElement>
}) {
    return <button
        type="button"
        role="checkbox"
        aria-checked={!!props.checked}
        className={['selector-row', 'input-checkbox', props.className].filter(Boolean).join(' ')}
        data-text={props.text}
        onClick={props.onClick}
    >
        <CheckboxText icon={<span className="selector-box" aria-hidden="true" />}>
            <span>{props.text}</span>
            {props.description && <span className="input-checkbox-description">{props.description}</span>}
        </CheckboxText>
    </button>
}

export function InputFiles(props: {
    label: string
    allFiles: Files
    filesPk: Pk[]
    onDelete: (pk: Pk) => void
    onChange: ChangeEventHandler<HTMLInputElement>
}) {
    return <div className="input-files">
        <div className="input-files_list">
            {props.filesPk.map(pk => {
                const name = props.allFiles[pk].file
                const url = '/mediafiles/' + name.split('/').map(encodeURIComponent).join('/')
                return <div key={pk} className="selector-row input-files-file">
                    <CheckboxText icon={
                        <button type="button" className="file-cross" onClick={() => props.onDelete(pk)}
                            aria-label={`Удалить файл ${name}`} title="Удалить файл">
                            <span aria-hidden="true" />
                        </button>
                    }>
                        <a href={url} target="_blank" rel="noopener noreferrer">{name}</a>
                    </CheckboxText>
                </div>
            })}
        </div>
        <InputFilesAdd label={props.label} onChange={props.onChange} />
    </div>
}

function InputFilesAdd(props: {
    label: string
    onChange: ChangeEventHandler<HTMLInputElement>
}) {
    return <div className="input-files_add">
        <input aria-label={props.label} type="file" onChange={props.onChange} multiple />
        <IconAttachment />
    </div>
}
