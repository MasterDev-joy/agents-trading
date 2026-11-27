from execution.paper_trader import PaperTrader


def test_scenario_complet():
    """Test un scénario complet : ACHAT → VENTE → ACHAT → VENTE"""
    
    print("\n" + "=" * 70)
    print("🧪 TEST COMPLET DU PAPER TRADER")
    print("=" * 70)
    
    # Créer un paper trader avec 10 000 $
    # SL 5.1%, TP 9.7% (comme notre stratégie swing validée)
    trader = PaperTrader(
        mode='swing',
        capital_initial=10000.0,
        sl_pct=0.051,
        tp_pct=0.097
    )
    trader.state.state_file = 'state_test.json'
    # Reset pour partir de zéro
    trader.state.reset(10000.0)
    
    # ============================================================
    # SCÉNARIO 1 : ACHAT puis TAKE-PROFIT
    # ============================================================
    print("\n" + "-" * 70)
    print("📈 SCÉNARIO 1 : ACHAT à $60,000 puis TAKE-PROFIT à $65,820")
    print("-" * 70)
    
    # Signal d'ACHAT
    print("\n🟢 Signal ACHAT reçu à $60,000")
    result = trader.executer_signal('ACHAT', 60000.0, force=55.0)
    print(f"   Action : {result['action']}")
    if result['action'] == 'ACHAT':
        print(f"   Quantité : {result['quantite']:.6f} BTC")
        print(f"   Montant : ${result['montant']:.2f}")
        print(f"   Stop-Loss : ${result['stop_loss']:,.2f}")
        print(f"   Take-Profit : ${result['take_profit']:,.2f}")
    
    # Afficher l'état
    trader.afficher_etat()
    
    # Prix monte à 65,820 (Take-Profit touché)
    print("\n🎯 Prix monte à $65,820 (Take-Profit touché)")
    result = trader.executer_signal('NEUTRE', 65820.0)
    print(f"   Action : {result['action']}")
    print(f"   Type : {result['type']}")
    if 'profit' in result:
        print(f"   Profit : ${result['profit']:,.2f}")
        print(f"   Rendement : {result['rendement']:+.2f}%")
    
    # ============================================================
    # SCÉNARIO 2 : ACHAT puis STOP-LOSS
    # ============================================================
    print("\n" + "-" * 70)
    print("📉 SCÉNARIO 2 : ACHAT à $62,000 puis STOP-LOSS à $58,838")
    print("-" * 70)
    
    # Signal d'ACHAT
    print("\n🟢 Signal ACHAT reçu à $62,000")
    result = trader.executer_signal('ACHAT', 62000.0, force=50.0)
    print(f"   Action : {result['action']}")
    if result['action'] == 'ACHAT':
        print(f"   Quantité : {result['quantite']:.6f} BTC")
        print(f"   Stop-Loss : ${result['stop_loss']:,.2f}")
        print(f"   Take-Profit : ${result['take_profit']:,.2f}")
    
    # Prix chute à 58,838 (Stop-Loss touché)
    print("\n🔴 Prix chute à $58,838 (Stop-Loss touché)")
    result = trader.executer_signal('NEUTRE', 58838.0)
    print(f"   Action : {result['action']}")
    print(f"   Type : {result['type']}")
    if 'profit' in result:
        print(f"   Perte : ${result['profit']:,.2f}")
        print(f"   Rendement : {result['rendement']:+.2f}%")
    
    # ============================================================
    # SCÉNARIO 3 : ACHAT puis signal de VENTE
    # ============================================================
    print("\n" + "-" * 70)
    print("📊 SCÉNARIO 3 : ACHAT à $63,000 puis signal VENTE à $64,500")
    print("-" * 70)
    
    # Signal d'ACHAT
    print("\n🟢 Signal ACHAT reçu à $63,000")
    result = trader.executer_signal('ACHAT', 63000.0, force=45.0)
    print(f"   Action : {result['action']}")
    
    # Signal de VENTE (stratégie)
    print("\n🔴 Signal VENTE reçu à $64,500")
    result = trader.executer_signal('VENTE', 64500.0)
    print(f"   Action : {result['action']}")
    print(f"   Type : {result['type']}")
    if 'profit' in result:
        print(f"   Profit : ${result['profit']:,.2f}")
        print(f"   Rendement : {result['rendement']:+.2f}%")
    
    # ============================================================
    # ÉTAT FINAL
    # ============================================================
    print("\n" + "=" * 70)
    print("📊 ÉTAT FINAL APRÈS 3 TRADES")
    print("=" * 70)
    trader.afficher_etat()
    
    # Afficher l'historique des trades
    trades = trader.state.get_trades()
    print(f"\n📜 HISTORIQUE DES {len(trades)} TRADES :")
    for i, trade in enumerate(trades, 1):
        emoji = "✅" if trade['profit'] > 0 else "❌"
        print(f"   {emoji} Trade #{trade['id']} ({trade['side']}) : "
              f"${trade['profit']:+,.2f} ({trade['rendement_pct']:+.2f}%) "
              f"- {trade['raison_sortie']}")
    
    print("\n" + "=" * 70)
    print("✅ TEST TERMINÉ")
    print("=" * 70)


if __name__ == "__main__":
    test_scenario_complet()