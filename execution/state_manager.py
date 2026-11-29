import json
import os
import shutil
from datetime import datetime

# Racine du projet : le fichier d'état ne dépend plus du dossier de lancement
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

class StateManager:
    """
    Persistance de l'état dans un fichier JSON.
    - Écriture atomique (pas de fichier à moitié écrit)
    - Un fichier illisible n'est JAMAIS écrasé : on l'archive et on s'arrête
    - Frais pris en compte à l'entrée et à la sortie
    """
    
    def __init__(self, state_file='state.json', frais_pct=0.001):
        if not os.path.isabs(state_file):
            state_file = os.path.join(RACINE, state_file)
        self.state_file = state_file
        self.frais_pct = frais_pct
        self.state = self._load_state()
        
    # ------------------------------------------------------------
    # Création / chargement / sauvegarde
    # ------------------------------------------------------------
    @staticmethod
    def _position_vide() -> dict:
        return {
            'ouverte': False, 'quantite': 0.0, 'prix_entree': 0.0,
            'timestamp_entree': None, 'stop_loss': 0.0, 'take_profit': 0.0,
            'side': None, 'frais_entree': 0.0
        }
    
    def _get_default_state(self) -> dict:
        return {
            'version': '1.1',
            'mode': 'swing',
            'capital_disponible': 10000.0,
            'capital_initial': 10000.0,
            'position': self._position_vide(),
            'trades': [],
            'stats': {
                'total_trades': 0, 'trades_gagnants': 0, 'trades_perdants': 0,
                'profit_total': 0.0, 'derniere_mise_a_jour': None
            },
            'derniere_analyse': None,
            'date_creation': datetime.now().isoformat()
        }
    
    def _load_state(self) -> dict:
        if os.path.exists(self.state_file):
            try:
                with open(self.state_file, 'r', encoding='utf-8') as f:
                    state = json.load(f)
                for cle, val in self._get_default_state().items():
                    state.setdefault(cle, val)
                for cle, val in self._position_vide().items():
                    state['position'].setdefault(cle, val)
                print(f"✅ État chargé depuis {self.state_file}")
                print(f"   💰 Capital : ${state['capital_disponible']:,.2f}")
                if state['position']['ouverte']:
                    p = state['position']
                    print(f"   🎯 Position {p['side']} : {p['quantite']:.6f} @ ${p['prix_entree']:,.2f}")
                return state
            except Exception as e:
                sauvegarde = f"{self.state_file}.corrupt-{datetime.now():%Y%m%d-%H%M%S}"
                shutil.copy2(self.state_file, sauvegarde)
                raise RuntimeError(
                    f"{self.state_file} est illisible ({e}). Copie conservée : {sauvegarde}. "
                    "Répare-le ou supprime-le manuellement : il ne sera PAS recréé automatiquement."
                ) from e

        state = self._get_default_state()
        self._save(state)
        print(f"🆕 Nouvel état créé : {self.state_file}")
        return state
    
    def _save(self, state: dict = None):
        if state is not None:
            self.state = state
        self.state['stats']['derniere_mise_a_jour'] = datetime.now().isoformat()

        tmp = self.state_file + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(self.state, f, indent=2, default=str)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.state_file)  # atomique
    
    def save(self):
        """Méthode publique pour sauvegarder l'état courant"""
        self._save()
    
    def reset(self, capital_initial: float = 10000.0):
        """Repart d'un état vierge avec le capital donné."""
        state = self._get_default_state()
        state['capital_disponible'] = capital_initial
        state['capital_initial'] = capital_initial
        self._save(state)
    # ------------------------------------------------------------
    # Lecture
    # ------------------------------------------------------------
    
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
    
    def get_equity(self, prix_actuel: float = None) -> float:
        """
        Valeur réelle du portefeuille : cash + argent engagé + PnL latent.
        Sans prix_actuel, la position est valorisée à son prix d'entrée.
        """
        cap = self.state['capital_disponible']
        pos = self.state['position']
        if not pos['ouverte']:
            return cap
        cout = pos['quantite'] * pos['prix_entree']
        if prix_actuel is None:
            return cap + cout
        if pos['side'] == 'LONG':
            brut = (prix_actuel - pos['prix_entree']) * pos['quantite']
        else:
            brut = (pos['prix_entree'] - prix_actuel) * pos['quantite']
        return cap + cout + brut

    def get_stats(self, prix_actuel: float = None) -> dict:
        """Retourne les statistiques enrichies"""
        stats = self.state['stats'].copy()
        total = stats['total_trades']
        equity = self.get_equity(prix_actuel)
        initial = self.get_capital_initial()

        stats['equity'] = equity
        stats['rendement_pct'] = (equity - initial) / initial * 100
        stats['win_rate'] = (stats['trades_gagnants'] / total * 100) if total else 0.0
        stats['profit_moyen'] = (stats['profit_total'] / total) if total else 0.0
        return stats
    
    # ------------------------------------------------------------
    # MÉTHODES D'ÉCRITURE
    # ------------------------------------------------------------
    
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
        frais = cout * self.frais_pct
        if cout > self.state['capital_disponible']:
            print(f"❌ Capital insuffisant : {self.state['capital_disponible']:.2f} < {cout:.2f}")
            return False
        
        # Débiter le capital
        self.state['capital_disponible'] -= (cout + frais)        
        # Mettre à jour la position
        self.state['position'] = {
            'ouverte': True,
            'quantite': quantite,
            'prix_entree': prix,
            'timestamp_entree': datetime.now().isoformat(),
            'stop_loss': stop_loss,
            'take_profit': take_profit,
            'side': side,
            'frais_entree': frais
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
        qte = pos['quantite']
        cout = qte * pos['prix_entree']
        
        # Calcul du profit selon le side
        if pos['side'] == 'LONG':
            brut = (prix_sortie - pos['prix_entree']) * qte
        else:
            brut = (pos['prix_entree'] - prix_sortie) * qte
        
        frais_entree = pos.get('frais_entree', 0.0)
        frais_sortie = qte * prix_sortie * self.frais_pct
        profit = brut - frais_entree - frais_sortie

        # Le capital récupère : mise + gain brut - frais de sortie
        # (les frais d'entrée ont déjà été débités à l'ouverture)
        self.state['capital_disponible'] += cout + brut - frais_sortie
        
        # Créer l'enregistrement du trade
        trade = {
            'id': len(self.state['trades']) + 1,
            'side': pos['side'],
            'timestamp_entree': pos['timestamp_entree'],
            'timestamp_sortie': datetime.now().isoformat(),
            'prix_entree': pos['prix_entree'],
            'prix_sortie': prix_sortie,
            'quantite': qte,
            'stop_loss': pos['stop_loss'],
            'take_profit': pos['take_profit'],
            'frais': frais_entree + frais_sortie,
            'profit': profit,
            'rendement_pct': profit / cout * 100,
            'raison_sortie': raison
        }
        
        # Mettre à jour les stats
        self.state['trades'].append(trade)
        self.state['stats']['total_trades'] += 1
        self.state['stats']['profit_total'] += profit
        
        if profit > 0:
            self.state['stats']['trades_gagnants'] += 1
        elif profit < 0:
            self.state['stats']['trades_perdants'] += 1

        # Réinitialiser la position
        self.state['position'] = self._position_vide()
        self.save()

        emoji = "✅" if profit > 0 else "❌"
        print(f"{emoji} Position fermée ({raison}) : ${profit:,.2f} ({trade['rendement_pct']:+.2f}%)")
        return trade
    
    def afficher_etat(self, prix_actuel: float = None):
        stats = self.get_stats(prix_actuel)
        pos = self.get_position()

        print("\n" + "=" * 60)
        print(f"📊 ÉTAT DE L'AGENT ({self.state['mode'].upper()})")
        print("=" * 60)
        print(f"💰 Cash disponible    : ${self.get_capital():,.2f}")
        print(f"🏦 Équité totale      : ${stats['equity']:,.2f}")
        print(f"💵 Capital initial    : ${self.get_capital_initial():,.2f}")
        print(f"📈 Rendement total    : {stats['rendement_pct']:+.2f}%")
        print(f"💵 Profit réalisé     : ${stats['profit_total']:,.2f}")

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