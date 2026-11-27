import json
import os
from datetime import datetime


class StateManager:
    """
    Gère la persistance de l'état de l'agent dans state.json.
    Permet à l'agent de reprendre exactement là où il s'est arrêté
    même après un redémarrage du PC.
    """
    
    def __init__(self, state_file='state.json'):
        self.state_file = state_file
        self.state = self._load_state()
    
    def _get_default_state(self) -> dict:
        """Retourne un état initial par défaut"""
        return {
            'version': '1.0',
            'mode': 'swing',
            'capital_disponible': 10000.0,
            'capital_initial': 10000.0,
            'position': {
                'ouverte': False,
                'quantite': 0.0,
                'prix_entree': 0.0,
                'timestamp_entree': None,
                'stop_loss': 0.0,
                'take_profit': 0.0,
                'side': None  # 'LONG' ou 'SHORT'
            },
            'trades': [],
            'stats': {
                'total_trades': 0,
                'trades_gagnants': 0,
                'trades_perdants': 0,
                'profit_total': 0.0,
                'derniere_mise_a_jour': None
            },
            'derniere_analyse': None,
            'date_creation': datetime.now().isoformat()
        }
    
    def _load_state(self) -> dict:
        """Charge l'état depuis le fichier ou crée un état initial"""
        if os.path.exists(self.state_file):
            try:
                with open(self.state_file, 'r', encoding='utf-8') as f:
                    state = json.load(f)
                print(f"✅ État chargé depuis {self.state_file}")
                print(f"   💰 Capital : ${state['capital_disponible']:,.2f}")
                if state['position']['ouverte']:
                    print(f"   🎯 Position ouverte : {state['position']['quantite']:.6f} @ ${state['position']['prix_entree']:,.2f}")
                return state
            except Exception as e:
                print(f"⚠️ Erreur lecture {self.state_file} : {e}")
                print("   Création d'un nouvel état.")
        
        # Créer un nouvel état
        state = self._get_default_state()
        self._save(state)
        print(f"🆕 Nouvel état créé : {self.state_file}")
        return state
    
    def _save(self, state: dict = None):
        """Sauvegarde l'état dans le fichier"""
        if state is not None:
            self.state = state
        
        self.state['stats']['derniere_mise_a_jour'] = datetime.now().isoformat()
        
        try:
            with open(self.state_file, 'w', encoding='utf-8') as f:
                json.dump(self.state, f, indent=2, default=str)
        except Exception as e:
            print(f"❌ Erreur sauvegarde état : {e}")
    
    def save(self):
        """Méthode publique pour sauvegarder l'état courant"""
        self._save()
    
    # ============================================================
    # MÉTHODES DE LECTURE
    # ============================================================
    
    def get_capital(self) -> float:
        """Retourne le capital disponible"""
        return self.state['capital_disponible']
    
    def get_capital_initial(self) -> float:
        """Retourne le capital initial"""
        return self.state['capital_initial']
    
    def get_position(self) -> dict:
        """Retourne la position courante"""
        return self.state['position']
    
    def has_open_position(self) -> bool:
        """Vérifie si une position est ouverte"""
        return self.state['position']['ouverte']
    
    def get_trades(self) -> list:
        """Retourne l'historique des trades"""
        return self.state['trades']
    
    def get_stats(self) -> dict:
        """Retourne les statistiques enrichies"""
        stats = self.state['stats'].copy()
        total = stats['total_trades']
        
        if total > 0:
            stats['win_rate'] = (stats['trades_gagnants'] / total) * 100
            capital_actuel = self.get_capital()
            stats['rendement_pct'] = ((capital_actuel - self.get_capital_initial()) 
                                      / self.get_capital_initial()) * 100
            
            # Calcul du profit moyen par trade
            stats['profit_moyen'] = stats['profit_total'] / total
        else:
            stats['win_rate'] = 0.0
            stats['rendement_pct'] = 0.0
            stats['profit_moyen'] = 0.0
        
        return stats
    
    # ============================================================
    # MÉTHODES D'ÉCRITURE
    # ============================================================
    
    def ouvrir_position(self, quantite: float, prix: float, 
                       stop_loss: float, take_profit: float, 
                       side: str = 'LONG') -> bool:
        """
        Ouvre une nouvelle position.
        
        Args:
            quantite: Quantité d'actif achetée
            prix: Prix d'entrée
            stop_loss: Prix du stop-loss
            take_profit: Prix du take-profit
            side: 'LONG' (achat) ou 'SHORT' (vente)
        
        Returns:
            True si succès, False sinon
        """
        if self.has_open_position():
            print("❌ Impossible d'ouvrir : une position est déjà ouverte")
            return False
        
        cout = quantite * prix
        if cout > self.state['capital_disponible']:
            print(f"❌ Capital insuffisant : {self.state['capital_disponible']:.2f} < {cout:.2f}")
            return False
        
        # Débiter le capital
        self.state['capital_disponible'] -= cout
        
        # Mettre à jour la position
        self.state['position'] = {
            'ouverte': True,
            'quantite': quantite,
            'prix_entree': prix,
            'timestamp_entree': datetime.now().isoformat(),
            'stop_loss': stop_loss,
            'take_profit': take_profit,
            'side': side
        }
        
        self.save()
        print(f"✅ Position {side} ouverte : {quantite:.6f} @ ${prix:,.2f}")
        return True
    
    def fermer_position(self, prix_sortie: float, raison: str) -> dict:
        """
        Ferme la position ouverte.
        
        Args:
            prix_sortie: Prix de sortie
            raison: 'STOP-LOSS', 'TAKE-PROFIT', 'SIGNAL', 'MANUEL'
        
        Returns:
            dict avec les détails du trade
        """
        if not self.has_open_position():
            print("❌ Aucune position à fermer")
            return None
        
        pos = self.state['position']
        side = pos['side']
        
        # Calcul du profit selon le side
        if side == 'LONG':
            profit = (prix_sortie - pos['prix_entree']) * pos['quantite']
        else:  # SHORT
            profit = (pos['prix_entree'] - prix_sortie) * pos['quantite']
        
        # Créditer le capital (montant de sortie)
        if side == 'LONG':
            montant_sortie = pos['quantite'] * prix_sortie
        else:
            # Pour un short : on récupère le capital initial + profit
            montant_sortie = (pos['quantite'] * pos['prix_entree']) + profit
        
        self.state['capital_disponible'] += montant_sortie
        
        # Créer l'enregistrement du trade
        trade = {
            'id': len(self.state['trades']) + 1,
            'side': side,
            'timestamp_entree': pos['timestamp_entree'],
            'timestamp_sortie': datetime.now().isoformat(),
            'prix_entree': pos['prix_entree'],
            'prix_sortie': prix_sortie,
            'quantite': pos['quantite'],
            'stop_loss': pos['stop_loss'],
            'take_profit': pos['take_profit'],
            'profit': profit,
            'rendement_pct': (profit / (pos['quantite'] * pos['prix_entree'])) * 100,
            'raison_sortie': raison
        }
        
        # Mettre à jour les stats
        self.state['trades'].append(trade)
        self.state['stats']['total_trades'] += 1
        self.state['stats']['profit_total'] += profit
        
        if profit > 0:
            self.state['stats']['trades_gagnants'] += 1
        else:
            self.state['stats']['trades_perdants'] += 1
        
        # Réinitialiser la position
        self.state['position'] = {
            'ouverte': False,
            'quantite': 0.0,
            'prix_entree': 0.0,
            'timestamp_entree': None,
            'stop_loss': 0.0,
            'take_profit': 0.0,
            'side': None
        }
        
        self.save()
        
        emoji = "✅" if profit > 0 else "❌"
        print(f"{emoji} Position fermée ({raison}) : Profit = ${profit:,.2f} ({trade['rendement_pct']:+.2f}%)")
        
        return trade
    
    def reset(self, nouveau_capital: float = None):
        """Réinitialise l'état (utile pour les tests)"""
        capital = nouveau_capital if nouveau_capital else self.state['capital_initial']
        self.state = self._get_default_state()
        self.state['capital_disponible'] = capital
        self.state['capital_initial'] = capital
        self.save()
        print(f"🔄 État réinitialisé avec ${capital:,.2f}")
    
    def afficher_etat(self):
        """Affiche un résumé de l'état courant"""
        stats = self.get_stats()
        pos = self.get_position()
        
        print("\n" + "=" * 60)
        print(f"📊 ÉTAT DE L'AGENT ({self.state['mode'].upper()})")
        print("=" * 60)
        print(f"💰 Capital disponible : ${self.get_capital():,.2f}")
        print(f"💵 Capital initial    : ${self.get_capital_initial():,.2f}")
        print(f"📈 Rendement total    : {stats['rendement_pct']:+.2f}%")
        print(f"💵 Profit total       : ${stats['profit_total']:,.2f}")
        
        print(f"\n📊 STATISTIQUES :")
        print(f"   Total trades      : {stats['total_trades']}")
        print(f"   Gagnants          : {stats['trades_gagnants']}")
        print(f"   Perdants          : {stats['trades_perdants']}")
        print(f"   Win Rate          : {stats['win_rate']:.1f}%")
        print(f"   Profit moyen      : ${stats['profit_moyen']:,.2f}")
        
        if pos['ouverte']:
            print(f"\n🎯 POSITION OUVERTE ({pos['side']}) :")
            print(f"   Quantité          : {pos['quantite']:.6f}")
            print(f"   Prix d'entrée     : ${pos['prix_entree']:,.2f}")
            print(f"   Stop-Loss         : ${pos['stop_loss']:,.2f}")
            print(f"   Take-Profit       : ${pos['take_profit']:,.2f}")
            print(f"   Ouverte depuis    : {pos['timestamp_entree']}")
        else:
            print(f"\n😴 Aucune position ouverte")
        
        print("=" * 60)