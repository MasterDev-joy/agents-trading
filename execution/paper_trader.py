from execution.state_manager import StateManager
from strategy.risk_manager import RiskManager


class PaperTrader:
    """
    Simule l'exécution des ordres avec les vrais prix du marché.
    - Shorts désactivés par défaut (Binance spot ne permet pas de short)
    - Frais pris en compte (via StateManager)
    - Fichier d'état configurable (utiliser un fichier dédié pour les tests)
    """
        
    def __init__(self, mode='swing', capital_initial=10000.0,
                 sl_pct=0.051, tp_pct=0.097,
                 allow_short=False, frais_pct=0.001,
                 state_file='state.json'):
        self.mode = mode
        self.allow_short = allow_short
        self.state = StateManager(state_file, frais_pct=frais_pct)
        self.risk_manager = RiskManager(stop_loss_pct=sl_pct, take_profit_pct=tp_pct)

        # Capital initial : modifiable seulement tant que rien n'a été tradé
        if (not self.state.get_trades()
                and not self.state.has_open_position()
                and self.state.get_capital_initial() != capital_initial):
            self.state.reset(capital_initial)
            print(f"💰 Capital initialisé à ${capital_initial:,.2f}")

        self.state.state['mode'] = mode
        self.state.save()
    
    def executer_signal(self, signal: str, prix_actuel: float, force: float = 0.0) -> dict:
        """
        Appelé :
          - à chaque bougie clôturée avec le vrai signal
          - entre deux bougies avec 'NEUTRE' pour surveiller SL/TP
        """
        pos = self.state.get_position()

        if pos['ouverte']:
            sl, tp = pos['stop_loss'], pos['take_profit']

            if pos['side'] == 'LONG':
                if prix_actuel <= sl:
                    return self._fermer(prix_actuel, 'STOP-LOSS', 'VENTE')
                if prix_actuel >= tp:
                    return self._fermer(prix_actuel, 'TAKE-PROFIT', 'VENTE')
                if signal == 'VENTE':
                    return self._fermer(prix_actuel, 'SIGNAL', 'VENTE')
            else:  # SHORT
                if prix_actuel >= sl:
                    return self._fermer(prix_actuel, 'STOP-LOSS', 'ACHAT')
                if prix_actuel <= tp:
                    return self._fermer(prix_actuel, 'TAKE-PROFIT', 'ACHAT')
                if signal == 'ACHAT':
                    return self._fermer(prix_actuel, 'SIGNAL', 'ACHAT')

            return {
                'action': 'HOLD',
                'type': 'POSITION_OUVERTE',
                'prix': prix_actuel,
                'profit_flottant': self._calculer_profit_flottant(prix_actuel)
            }

        # Pas de position
        if signal == 'ACHAT':
            return self._ouvrir('LONG', prix_actuel, force)
        if signal == 'VENTE' and self.allow_short:
            return self._ouvrir('SHORT', prix_actuel, force)

        return {'action': 'WAIT', 'type': 'PAS_DE_SIGNAL', 'prix': prix_actuel}
    
    def _fermer(self, prix: float, raison: str, action: str) -> dict:
        trade = self.state.fermer_position(prix, raison)
        return {
            'action': action,
            'type': raison,
            'prix': prix,
            'profit': trade['profit'] if trade else 0,
            'rendement': trade['rendement_pct'] if trade else 0
        }
    
    def _ouvrir(self, side: str, prix: float, force: float) -> dict:
        capital = self.state.get_capital()
        montant = capital * self.risk_manager.max_position_size

        if montant < 10:
            return {'action': 'SKIP', 'type': 'MONTANT_TROP_FAIBLE', 'prix': prix,
                    'raison': f'Montant ${montant:.2f} < minimum 10$'}

        quantite = montant / prix
        if side == 'LONG':
            stop_loss = self.risk_manager.calculer_stop_loss(prix)
            take_profit = self.risk_manager.calculer_take_profit(prix)
        else:
            stop_loss = prix * (1 + self.risk_manager.stop_loss_pct)
            take_profit = prix * (1 - self.risk_manager.take_profit_pct)

        ok = self.state.ouvrir_position(quantite=quantite, prix=prix,
                                        stop_loss=stop_loss, take_profit=take_profit,
                                        side=side)
        if not ok:
            return {'action': 'ERROR', 'type': 'ECHEC_OUVERTURE', 'prix': prix}

        return {
            'action': 'ACHAT' if side == 'LONG' else 'VENTE',
            'type': 'SIGNAL',
            'side': side,
            'prix': prix,
            'quantite': quantite,
            'montant': montant,
            'stop_loss': stop_loss,
            'take_profit': take_profit,
            'force': force
        }
    
    def _calculer_profit_flottant(self, prix_actuel: float) -> float:
        pos = self.state.get_position()
        if not pos['ouverte']:
            return 0.0
        if pos['side'] == 'LONG':
            return (prix_actuel - pos['prix_entree']) * pos['quantite']
        return (pos['prix_entree'] - prix_actuel) * pos['quantite']

    def afficher_etat(self, prix_actuel: float = None):
        self.state.afficher_etat(prix_actuel)