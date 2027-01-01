import { MouseEventHandler, ReactElement } from 'react'
import { Pk } from '../../types'
import './Button.css'

export function Button(props: {
    pk?: Pk
    text: string
    unfinished?: boolean
    selected?: boolean
    onClick?: MouseEventHandler<HTMLButtonElement>
    onContextMenu?: MouseEventHandler<HTMLButtonElement>
}) {
    return <button type="button"
        className={`button${props.selected ? ' selected' : ''}`}
        data-unfinished={props.unfinished || undefined}
        data-pk={props.pk}
        aria-pressed={props.selected}
        onClick={props.onClick}
        onContextMenu={props.onContextMenu}
    >
        {props.text}
    </button>
}

export function GroupButton(props: {
    element: ReactElement | ReactElement[]
}) {
    return <div className="group-button">
        {props.element}
    </div>
}
