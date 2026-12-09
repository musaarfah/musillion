// Display settings of the edition this site shows. The backend (backend/app/settings.py) owns the rules;
// keep secondsPerQuestion in step with it so the timer ring matches the server's clock.
export const edition = { id: 'pk', secondsPerQuestion: 25 } as const;
