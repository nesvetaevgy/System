import { ChangeEventHandler, MouseEventHandler, ReactElement } from 'react'
import { File, Files, Pk } from '../../types'
import { IconAttachment, IconCancel, IconCheckbox, IconCheckboxChecked } from '../icon/Icon'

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
    onBlur: ChangeEventHandler<HTMLTextAreaElement>
}) {
    const classes = [
        'input-text',
        props.title && 'title',
        props.important && 'important',
    ].filter(Boolean).join(' ')

    return <textarea
        className={classes}
        rows={props.title ? 1 : undefined}
        aria-label={props.label ?? props.placeholder}
        defaultValue={props.defaultValue}
        placeholder={props.placeholder}
        maxLength={props.maxLength}
        onBlur={props.onBlur}
    />
}

export function InputDate(props: {
    defaultValue: string
    onChange: ChangeEventHandler<HTMLInputElement>
}) {
    return <input
        className="input-date"
        aria-label="Дата занятия"
        type="date"
        defaultValue={props.defaultValue}
        onChange={props.onChange}
    />
}

export function InputCheckbox(props: {
    className?: string
    text: string
    description?: string
    checked?: boolean
    onClick?: MouseEventHandler<HTMLButtonElement>
}) {
    const classes = [
        'input-checkbox',
        props.className,
        props.checked && 'checked',
    ].filter(Boolean).join(' ')

    return <button
        type="button"
        role="checkbox"
        aria-checked={!!props.checked}
        className={classes}
        data-text={props.text}
        onClick={props.onClick}
    >
        {props.checked ? <IconCheckboxChecked /> : <IconCheckbox />}
        <span className="input-checkbox_text">
            <span className="input-checkbox-text">{props.text}</span>
            {props.description &&
                <span className="input-checkbox-description">{props.description}</span>}
        </span>
    </button>
}

export function InputFiles(props: {
    allFiles: Files
    filesPk: Pk[]
    fileDeleteOnClick: MouseEventHandler<SVGElement>
    onChange: ChangeEventHandler<HTMLInputElement>
}) {
    return <div className="input-files">
        <InputFilesList
            allFiles={props.allFiles}
            filesPk={props.filesPk}
            fileDeleteOnClick={props.fileDeleteOnClick}
        />
        <InputFilesAdd onChange={props.onChange} />
    </div>
}

function InputFilesList(props: {
    allFiles: Files
    filesPk: Pk[]
    fileDeleteOnClick: MouseEventHandler<SVGElement>
}) {
    return <div className="input-files_list">
        {props.filesPk.map(filePk =>
            <InputFilesFile key={filePk}
                file={{ pk: filePk, fields: props.allFiles[filePk] }}
                fileDeleteOnClick={props.fileDeleteOnClick}
            />,
        )}
    </div>
}

function InputFilesFile(props: {
    file: File
    fileDeleteOnClick: MouseEventHandler<SVGElement>
}) {
    function openFile() {
        window.open(`/mediafiles/${props.file.fields.file}`, '_blank')
    }

    return <div className="input-files-file" onClick={openFile}>
        {props.file.fields.file}
        <IconCancel pk={props.file.pk} onClick={props.fileDeleteOnClick} />
    </div>
}

function InputFilesAdd(props: {
    onChange: ChangeEventHandler<HTMLInputElement>
}) {
    return <div className="input-files_add">
        <input aria-label="Прикрепить файл" type="file" onChange={props.onChange} multiple />
        <IconAttachment />
    </div>
}
