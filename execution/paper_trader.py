from execution.state_manager import StateManager
from strategy.risk_manager import RiskManager


class PaperTrader:
    """
    Simule l'exécution des ordres en temps réel avec les vrais prix du marché.
    Utilise le StateManager pour persister l'état entre les redémarrages.
    """
    
    def __init__(self, mode='swing', capital_initial=10000.0, 
                 sl_pct=0.051, tp_pct=0.097):
        """
        Initialise le paper trader.
        
        Args:
            mode: 'swing', 'scalping' ou 'daytrading'
            capital_initial: Capital de départ en USD
            sl_pct: Pourcentage du Stop-Loss
            tp_pct: Pourcentage du Take-Profit
        """
        self.mode = mode
        self.state = StateManager('state.json')
        self.risk_manager = RiskManager(
            stop_loss_pct=sl_pct,
            take_profit_pct=tp_pct
        )
        
        # Si c'est la première utilisation, initialiser le capital
        if self.state.state.get('capital_initial') == 10000.0 and capital_initial != 10000.0:
            self.state.state['capital_disponible'] = capital_initial
            self.state.state['capital_initial'] = capital_initial
            self.state.state['mode'] = mode
            self.state.save()
            print(f"💰 Capital initialisé à ${capital_initial:,.2f} pour le mode {mode}")
    
    def executer_signal(self, signal: str, prix_actuel: float, 
                       force: float = 0.0) -> dict:
        """
        Exécute un signal de trading en paper trading.
        
        Args:
            signal: 'ACHAT', 'VENTE' ou 'NEUTRE'
            prix_actuel: Prix actuel du marché
            force: Force du signal (optionnel, pour logs)
        
        Returns:
            dict avec l'action effectuée et les détails
        """
        position = self.state.get_position()
        
        # ============================================================
        # CAS 1 : Position ouverte → Vérifier SL/TP/Signal
        # ============================================================
        if position['ouverte']:
            side = position['side']
            sl = position['stop_loss']
            tp = position['take_profit']
            
            # Pour un LONG :
            # - SL touché si prix <= sl
            # - TP touché si prix >= tp
            # Pour un SHORT :
            # - SL touché si prix >= sl
            # - TP touché si prix <= tp
            
            if side == 'LONG':
                # Stop-Loss touché ?
                if prix_actuel <= sl:
                    trade = self.state.fermer_position(prix_actuel, 'STOP-LOSS')
                    return {
                        'action': 'VENTE',
                        'type': 'STOP-LOSS',
                        'prix': prix_actuel,
                        'profit': trade['profit'] if trade else 0,
                        'rendement': trade['rendement_pct'] if trade else 0
                    }
                
                # Take-Profit touché ?
                if prix_actuel >= tp:
                    trade = self.state.fermer_position(prix_actuel, 'TAKE-PROFIT')
                    return {
                        'action': 'VENTE',
                        'type': 'TAKE-PROFIT',
                        'prix': prix_actuel,
                        'profit': trade['profit'] if trade else 0,
                        'rendement': trade['rendement_pct'] if trade else 0
                    }
                
                # Signal de VENTE (stratégie) ?
                if signal == 'VENTE':
                    trade = self.state.fermer_position(prix_actuel, 'SIGNAL')
                    return {
                        'action': 'VENTE',
                        'type': 'SIGNAL',
                        'prix': prix_actuel,
                        'profit': trade['profit'] if trade else 0,
                        'rendement': trade['rendement_pct'] if trade else 0
                    }
            
            else:  # SHORT
                # Stop-Loss touché ?
                if prix_actuel >= sl:
                    trade = self.state.fermer_position(prix_actuel, 'STOP-LOSS')
                    return {
                        'action': 'ACHAT',
                        'type': 'STOP-LOSS',
                        'prix': prix_actuel,
                        'profit': trade['profit'] if trade else 0,
                        'rendement': trade['rendement_pct'] if trade else 0
                    }
                
                # Take-Profit touché ?
                if prix_actuel <= tp:
                    trade = self.state.fermer_position(prix_actuel, 'TAKE-PROFIT')
                    return {
                        'action': 'ACHAT',
                        'type': 'TAKE-PROFIT',
                        'prix': prix_actuel,
                        'profit': trade['profit'] if trade else 0,
                        'rendement': trade['rendement_pct'] if trade else 0
                    }
                
                # Signal de ACHAT (clôture short) ?
                if signal == 'ACHAT':
                    trade = self.state.fermer_position(prix_actuel, 'SIGNAL')
                    return {
                        'action': 'ACHAT',
                        'type': 'SIGNAL',
                        'prix': prix_actuel,
                        'profit': trade['profit'] if trade else 0,
                        'rendement': trade['rendement_pct'] if trade else 0
                    }
            
            # Aucune action
            return {
                'action': 'HOLD',
                'type': 'POSITION_OUVERTE',
                'prix': prix_actuel,
                'profit_flottant': self._calculer_profit_flottant(prix_actuel)
            }
        
        # ============================================================
        # CAS 2 : Pas de position → Vérifier signal d'entrée
        # ============================================================
        
        if signal == 'ACHAT':
            return self._ouvrir_long(prix_actuel, force)
        
        elif signal == 'VENTE':
            return self._ouvrir_short(prix_actuel, force)
        
        # Signal NEUTRE ou pas de position
        return {
            'action': 'WAIT',
            'type': 'PAS_DE_SIGNAL',
            'prix': prix_actuel
        }
    
    def _ouvrir_long(self, prix: float, force: float) -> dict:
        """Ouvre une position LONG (achat)"""
        capital = self.state.get_capital()
        montant_achat = capital * 0.95  # 95% du capital
        
        # Vérifier le montant minimum (Binance : ~10$)
        if montant_achat < 10:
            return {
                'action': 'SKIP',
                'type': 'MONTANT_TROP_FAIBLE',
                'prix': prix,
                'raison': f'Montant ${montant_achat:.2f} < minimum 10$'
            }
        
        quantite = montant_achat / prix
        stop_loss = self.risk_manager.calculer_stop_loss(prix)
        take_profit = self.risk_manager.calculer_take_profit(prix)
        
        succes = self.state.ouvrir_position(
            quantite=quantite,
            prix=prix,
            stop_loss=stop_loss,
            take_profit=take_profit,
            side='LONG'
        )
        
        if succes:
            return {
                'action': 'ACHAT',
                'type': 'SIGNAL',
                'side': 'LONG',
                'prix': prix,
                'quantite': quantite,
                'montant': montant_achat,
                'stop_loss': stop_loss,
                'take_profit': take_profit,
                'force': force
            }
        else:
            return {
                'action': 'ERROR',
                'type': 'ECHEC_OUVERTURE',
                'prix': prix
            }
    
    def _ouvrir_short(self, prix: float, force: float) -> dict:
        """Ouvre une position SHORT (vente à découvert)"""
        # Note : En paper trading pur, on simule le short sans vraiment vendre
        capital = self.state.get_capital()
        montant = capital * 0.95
        
        if montant < 10:
            return {
                'action': 'SKIP',
                'type': 'MONTANT_TROP_FAIBLE',
                'prix': prix,
                'raison': f'Montant ${montant:.2f} < minimum 10$'
            }
        
        quantite = montant / prix
        # Pour un short : SL au-dessus, TP en-dessous
        stop_loss = prix * (1 + self.risk_manager.stop_loss_pct)
        take_profit = prix * (1 - self.risk_manager.take_profit_pct)
        
        succes = self.state.ouvrir_position(
            quantite=quantite,
            prix=prix,
            stop_loss=stop_loss,
            take_profit=take_profit,
            side='SHORT'
        )
        
        if succes:
            return {
                'action': 'VENTE',
                'type': 'SIGNAL',
                'side': 'SHORT',
                'prix': prix,
                'quantite': quantite,
                'montant': montant,
                'stop_loss': stop_loss,
                'take_profit': take_profit,
                'force': force
            }
        else:
            return {
                'action': 'ERROR',
                'type': 'ECHEC_OUVERTURE',
                'prix': prix
            }
    
    def _calculer_profit_flottant(self, prix_actuel: float) -> float:
        """Calcule le profit/perte flottant de la position ouverte"""
        pos = self.state.get_position()
        if not pos['ouverte']:
            return 0.0
        
        if pos['side'] == 'LONG':
            return (prix_actuel - pos['prix_entree']) * pos['quantite']
        else:  # SHORT
            return (pos['prix_entree'] - prix_actuel) * pos['quantite']
    
    def afficher_etat(self):
        """Affiche l'état complet du paper trader"""
        self.state.afficher_etat()