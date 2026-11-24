import pandas as pd
import pandas_ta as ta

def calculer_indicateurs(df: pd.DataFrame) -> pd.DataFrame:
    """
    Ajoute les indicateurs techniques au DataFrame.
    Entrée : DataFrame avec colonnes ['timestamp', 'open', 'high', 'low', 'close', 'volume']
    Sortie : DataFrame enrichi avec RSI, MACD, Bollinger Bands, SMA
    """
    df_ind = df.copy()
    
    # 1. RSI (Relative Strength Index)
    df_ind['RSI'] = ta.rsi(df_ind['close'], length=14)
    
    # 2. MACD
    macd = ta.macd(df_ind['close'], fast=12, slow=26, signal=9)
    df_ind['MACD'] = macd.iloc[:, 0]
    df_ind['MACD_Signal'] = macd.iloc[:, 1]
    df_ind['MACD_Hist'] = macd.iloc[:, 2]
    
    # 3. Bandes de Bollinger
    bbands = ta.bbands(df_ind['close'], length=20, std=2)
    df_ind['BB_Lower'] = bbands.iloc[:, 0]    # Bande INFÉRIEURE
    df_ind['BB_Middle'] = bbands.iloc[:, 1]   # Bande MÉDIANE
    df_ind['BB_Upper'] = bbands.iloc[:, 2]    # Bande SUPÉRIEURE
    
    # 4. Moyennes mobiles simples (SMA) - CRUCIAL pour le filtre de tendance
    df_ind['SMA_20'] = ta.sma(df_ind['close'], length=20)
    df_ind['SMA_50'] = ta.sma(df_ind['close'], length=50)  # ⭐ Filtre de tendance
    df_ind['SMA_200'] = ta.sma(df_ind['close'], length=200)  # Tendance long terme
    
    # 5. NOUVEAU : Calcul de la position relative par rapport aux SMA
    # Permet de savoir si on est en tendance haussière ou baissière
    dernier_prix = df_ind['close']
    df_ind['position_vs_SMA50'] = ((dernier_prix - df_ind['SMA_50']) / df_ind['SMA_50']) * 100
    df_ind['position_vs_SMA200'] = ((dernier_prix - df_ind['SMA_200']) / df_ind['SMA_200']) * 100
    
    return df_ind


def analyser_signal(df_ind: pd.DataFrame) -> dict:
    """
    Analyse les indicateurs et génère un signal avec FILTRE DE TENDANCE.
    Règle d'or : Ne jamais acheter dans une tendance baissière (Prix < SMA_50)
    """
    dernier = df_ind.iloc[-1]
    precedent = df_ind.iloc[-2]
    
    analyse = {
        'prix': dernier['close'],
        'indicateurs': {},
        'signal': 'NEUTRE',
        'force': 0,
        'raisons': [],
        'tendance': 'NEUTRE'  # ⭐ NOUVEAU : Indique la tendance de fond
    }
    
    # ============================================================
    # ÉTAPE 1 : Déterminer la tendance de fond (FILTRE SMA_50)
    # ============================================================
    prix = dernier['close']
    sma_50 = dernier['SMA_50']
    sma_200 = dernier['SMA_200']
    
    # Protection contre les NaN (au début des données)
    if pd.isna(sma_50) or pd.isna(sma_200):
        tendance = 'INCONNUE'
    elif prix > sma_50 and sma_50 > sma_200:
        tendance = 'HAUSSIERE_FORTE'  # Prix > SMA50 > SMA200
    elif prix > sma_50:
        tendance = 'HAUSSIERE'        # Prix au-dessus de SMA50
    elif prix < sma_50 and sma_50 < sma_200:
        tendance = 'BAISSIERE_FORTE'  # Prix < SMA50 < SMA200
    elif prix < sma_50:
        tendance = 'BAISSIERE'        # Prix sous SMA50
    else:
        tendance = 'NEUTRE'
    
    analyse['tendance'] = tendance
    
    # ============================================================
    # ÉTAPE 2 : Analyse technique classique (RSI, MACD, Bollinger)
    # ============================================================
    
    # RSI
    rsi = dernier['RSI']
    if not pd.isna(rsi):
        analyse['indicateurs']['RSI'] = round(rsi, 2)
        
        if rsi < 30:
            analyse['force'] += 30
            analyse['raisons'].append(f"RSI={rsi:.1f} (survendu)")
        elif rsi > 70:
            analyse['force'] -= 30
            analyse['raisons'].append(f"RSI={rsi:.1f} (suracheté)")
    
    # MACD
    macd_hist = dernier['MACD_Hist']
    macd_hist_prec = precedent['MACD_Hist']
    
    if not pd.isna(macd_hist) and not pd.isna(macd_hist_prec):
        analyse['indicateurs']['MACD_Hist'] = round(macd_hist, 2)
        
        if macd_hist > 0 and macd_hist_prec <= 0:
            analyse['force'] += 25
            analyse['raisons'].append("MACD croisement haussier")
        elif macd_hist < 0 and macd_hist_prec >= 0:
            analyse['force'] -= 25
            analyse['raisons'].append("MACD croisement baissier")
    
    # Bandes de Bollinger
    bb_lower = dernier['BB_Lower']
    bb_upper = dernier['BB_Upper']
    
    if not pd.isna(bb_lower) and not pd.isna(bb_upper):
        if prix <= bb_lower:
            analyse['force'] += 20
            analyse['raisons'].append("Prix touche bande Bollinger inférieure (survendu)")
        elif prix >= bb_upper:
            analyse['force'] -= 20
            analyse['raisons'].append("Prix touche bande Bollinger supérieure (suracheté)")
    
    # ============================================================
    # ÉTAPE 3 : FILTRE DE TENDANCE (le plus important !)
    # ============================================================
    
    # 🛑 RÈGLE N°1 : Ne JAMAIS acheter si tendance baissière
    if tendance in ['BAISSIERE', 'BAISSIERE_FORTE']:
        if analyse['signal'] == 'ACHAT' or analyse['force'] > 0:
            # On annule le signal d'achat
            analyse['force'] = min(analyse['force'], -10)  # Force devient négative
            analyse['raisons'].append(f"🛑 FILTRE SMA_50 : Tendance {tendance} - ACHAT bloqué")
    
    # 🛑 RÈGLE N°2 : Ne JAMAIS vendre si tendance haussière forte
    if tendance in ['HAUSSIERE_FORTE']:
        if analyse['signal'] == 'VENTE' or analyse['force'] < 0:
            # On annule le signal de vente
            analyse['force'] = max(analyse['force'], 10)  # Force devient positive
            analyse['raisons'].append(f"🛑 FILTRE SMA_50 : Tendance {tendance} - VENTE bloquée")
    
    # ============================================================
    # ÉTAPE 4 : Bonus de tendance (renforce les signaux dans le bon sens)
    # ============================================================
    
    # Si tendance haussière ET signal d'achat → bonus de force
    if tendance in ['HAUSSIERE', 'HAUSSIERE_FORTE'] and analyse['force'] > 0:
        bonus = 15 if tendance == 'HAUSSIERE_FORTE' else 10
        analyse['force'] += bonus
        analyse['raisons'].append(f"✨ Bonus tendance {tendance} (+{bonus})")
    
    # Si tendance baissière ET signal de vente → bonus de force
    if tendance in ['BAISSIERE', 'BAISSIERE_FORTE'] and analyse['force'] < 0:
        bonus = -15 if tendance == 'BAISSIERE_FORTE' else -10
        analyse['force'] += bonus
        analyse['raisons'].append(f"✨ Bonus tendance {tendance} ({bonus})")
    
    # ============================================================
    # ÉTAPE 5 : Signal final
    # ============================================================
    if analyse['force'] >= 40:
        analyse['signal'] = 'ACHAT'
    elif analyse['force'] <= -40:
        analyse['signal'] = 'VENTE'
    else:
        analyse['signal'] = 'NEUTRE'
    
    return analyse