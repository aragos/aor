/** Shared symbols for game-table controls and quantities. */
export function TableIcon({kind}: {kind: 'user' | 'cash' | 'feedback' | 'income' | 'misery' | 'ship' | 'cards' | 'token' | 'advances' | 'map' | 'commodities' | 'activity' | 'notes' | 'players' | 'agreements'}) {
    return <svg className="table-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor"
        strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        {kind === 'user' && <>
            <circle cx="12" cy="12" r="9"/>
            <circle cx="12" cy="9.5" r="3.25"/>
            <path d="M5.5 18.2c2.1-5.2 10.9-5.2 13 0"/>
        </>}
        {kind === 'feedback' && <>
            <rect x="7" y="3" width="6" height="4" rx=".5"/>
            <path d="M7 4.5H5a2 2 0 0 0-2 2V19a2 2 0 0 0 2 2h3M13 4.5h2a2 2 0 0 1 2 2v1M7 11h5m-5 4h2"/>
            <path d="M18.5 10.5a2.12 2.12 0 0 1 3 3L15 20l-4 1 1-4Z"/>
        </>}
        {kind === 'cash' && <><circle cx="11" cy="11" r="7"/><path d="M10 7h3M9 10h4M9 13h4M11 7v7M17 7a7 7 0 0 1-1 13"/></>}
        {kind === 'income' && <path d="M4 19h16M5 15l5-5 4 3 6-9M14 4h6v6"/>}
        {kind === 'misery' && <><circle cx="12" cy="12" r="9"/><path d="M8 9h1m6 0h1M8 17q4-6 8 0"/></>}
        {kind === 'ship' && <path d="M3 16h18l-4 5H7ZM12 3v13M10 4L4 13h6M14 6l6 7h-6"/>}
        {kind === 'cards' && <><rect x="7" y="3" width="13" height="17" rx="2"/><path d="M4 6H2v15a1 1 0 0 0 1 1h13M11 8h5M11 12h5"/></>}
        {kind === 'token' && <><rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 9h8M12 9v8"/></>}
        {kind === 'advances' && <path d="M12 5v15M12 5Q7 2 2 4v15q5-2 10 1 5-3 10-1V4q-5-2-10 1Z"/>}
        {kind === 'map' && <><path d="m3 6 6-3 6 3 6-3v15l-6 3-6-3-6 3ZM9 3v15M15 6v15"/><path d="m5 12 2-1m4-1 2 1m4 1 2-1"/></>}
        {kind === 'commodities' && <>
            <path d="m8 2 4 1 4-1-2 5h-4Z"/>
            <path d="M8 7h8M9 7c-2 3-6 6-6 10 0 4 4 5 9 5s9-1 9-5c0-4-4-7-6-10"/>
            <path d="M14.5 11.5h-4a1.5 1.5 0 0 0 0 3h3a1.5 1.5 0 0 1 0 3h-4M12 10v1.5M12 17.5V19"/>
        </>}
        {kind === 'agreements' && <>
            <path d="M1 12l3-7 3 1-3 7ZM23 12l-3-7-3 1 3 7Z"/>
            <path d="M7 6h10M12 6l-4 4a2.5 2.5 0 0 0 3.5 0l1.5-1.5 6 6 1-1.5"/>
            <path d="M4 13l7 6a2 2 0 0 0 3-1 2.5 2.5 0 0 0 3-1.5q2 0 2-2M14 18l-3-3M17 16.5 13.5 13"/>
        </>}
        {kind === 'activity' && <>
            <path d="M3 4v5h5M3.5 9a9 9 0 1 1 .5 7"/>
            <path d="M12 7v5l4 2.5"/>
        </>}
        {kind === 'notes' && <>
            <path d="M6 17C5 9 12 3 21 2l-2 6-4 2h3c-2 5-7 8-12 7Z"/>
            <path d="M2 22 14 9M10 21h11"/>
        </>}
        {kind === 'players' && <><circle cx="9" cy="7" r="4"/><path d="M2 21v-3a7 7 0 0 1 14 0v3M16 4a4 4 0 0 1 0 8M19 15a6 6 0 0 1 3 6"/></>}
    </svg>;
}
