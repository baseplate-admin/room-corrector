import { createRootRoute, Outlet } from '@tanstack/react-router';
import { AudioLines } from 'lucide-react';

export const Route = createRootRoute({
    component: () => (
        <>
            <header className="border-b bg-card">
                <div className="mx-auto flex max-w-6xl items-center gap-3 px-7 py-4 text-sm font-semibold">
                    <AudioLines aria-hidden="true" className="size-5 text-sky-400" />
                    Room Corrector
                </div>
            </header>
            <Outlet />
        </>
    ),
});
