import {
    createRouter,
    RouterProvider,
    createHashHistory,
} from '@tanstack/react-router';

import { routeTree } from './routeTree.gen';

// Hash history: works with pywebview's local static server and file:// —
// client-side nav becomes #/about instead of /about (no server fallback needed).
const router = createRouter({
    routeTree,
    history: createHashHistory(),
    defaultPreload: 'intent',
    scrollRestoration: true,
});

// Register things for typesafety
declare module '@tanstack/react-router' {
    interface Register {
        router: typeof router;
    }
}
const App = () => {
    return <RouterProvider router={router} />;
};

export default App;
