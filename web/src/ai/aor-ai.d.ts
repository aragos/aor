declare module 'aor-ai' {
    export function negotiateAgreement(workJson: string): string | null;
    export function promisedAgreementPlay(workJson: string): string | null;
    export function chooseBotMove(observationJson: string, modelJson: string, difficulty: string, seed: number): string;
    export class HardBotSelector {
        constructor(modelJson: string, playerCount: number, market?: boolean);
        choose(observationJson: string, initiativeJson: string | null, finishJson: string | null, seed: number): string;
    }
}
