import {useEffect, useRef, useState} from 'react';
import type {ReactNode} from 'react';
import {t} from './messages';
import {TableIcon} from './TableIcon';

/** Keep controls mounted after their trigger in tab order so closing preserves drafts. */
export function TableMenu({id, name, children}: {
    id: 'configuration' | 'personal'; name?: string; children: ReactNode;
}) {
    const [open, setOpen] = useState(false);
    const menu = useRef<HTMLDivElement>(null);
    const trigger = useRef<HTMLButtonElement>(null);
    const personal = id === 'personal';
    const label = t(personal ? 'options.personal' : 'table.configuration');
    useEffect(() => {
        if (!open) return;
        const dismissOutside = ({target}: Event) => {
            // A help dialog can be portaled elsewhere and return focus to this menu.
            if (target instanceof Element && !menu.current?.contains(target) && !target.closest('dialog')) {
                setOpen(false);
            }
        };
        document.addEventListener('pointerdown', dismissOutside);
        document.addEventListener('focusin', dismissOutside);
        return () => {
            document.removeEventListener('pointerdown', dismissOutside);
            document.removeEventListener('focusin', dismissOutside);
        };
    }, [open]);

    function close() {
        trigger.current?.focus({preventScroll: true});
        setOpen(false);
    }

    return <div className="table-menu" ref={menu} onKeyDown={event => {
        if (open && event.key === 'Escape' && event.target instanceof Element && !event.target.closest('dialog')) {
            event.preventDefault();
            close();
        }
    }}>
        <button ref={trigger} id={`tool-${id}`} type="button" className="tool-trigger"
            aria-expanded={open} aria-controls={`tool-panel-${id}`}
            aria-label={name ? `${name} · ${label}` : label}
            onClick={event => {
                event.currentTarget.focus({preventScroll: true});
                setOpen(!open);
            }}>
            {personal && <TableIcon kind="user"/>}
            <span className={personal ? 'user-name' : 'game-name'} title={name ?? label}>{name ?? t('options.short')}</span>
        </button>
        <section id={`tool-panel-${id}`} className="tool-panel" hidden={!open}
            aria-labelledby={`tool-${id}`}>
            <header>
                {open && <button className="tool-close" type="button"
                    aria-label={t('table.closeMenu')} onClick={close}>×</button>}
                <h3>{label}</h3>
            </header>
            <div className="tool-panel-content">{children}</div>
        </section>
    </div>;
}
