import pandas as pd
import pandas_ta as ta

def _col(df: pd.DataFrame, prefixe: str) -> pd.Series:
    """Récupère une colonne par préfixe (robuste aux changements de suffixe)."""
    for c in df.columns:
        if c.startswith(prefixe):
            return df[c]
    raise KeyError(f"Colonne {prefixe}* introuvable : {list(df.columns)}")

def calculer_indicateurs(df: pd.DataFrame) -> pd.DataFrame:
    """
    Ajoute les indicateurs techniques au DataFrame.
    Entrée : DataFrame avec colonnes ['timestamp', 'open', 'high', 'low', 'close', 'volume']
    Sortie : DataFrame enrichi avec RSI, MACD, Bollinger Bands, SMA
    """
    if len(df) < 35:
        raise ValueError(f"Pas assez de bougies ({len(df)}) pour calculer les indicateurs")
    
    df_ind = df.copy()
    
    # 1. RSI (Relative Strength Index)
    df_ind['RSI'] = ta.rsi(df_ind['close'], length=14)
    
    # 2. MACD
    macd = ta.macd(df_ind['close'], fast=12, slow=26, signal=9)
    df_ind['MACD'] = _col(macd, 'MACD_')
    df_ind['MACD_Hist'] = _col(macd, 'MACDh_')
    df_ind['MACD_Signal'] = _col(macd, 'MACDs_')
    
    # 3. Bandes de Bollinger
    bb = ta.bbands(df_ind['close'], length=20, std=2)
    df_ind['BB_Lower'] = _col(bb, 'BBL_')
    df_ind['BB_Middle'] = _col(bb, 'BBM_')
    df_ind['BB_Upper'] = _col(bb, 'BBU_')
    
    # 4. Moyennes mobiles simples (SMA) - CRUCIAL pour le filtre de tendance
    df_ind['SMA_20'] = ta.sma(df_ind['close'], length=20)
    df_ind['SMA_50'] = ta.sma(df_ind['close'], length=50)
    df_ind['SMA_200'] = ta.sma(df_ind['close'], length=200)
    
    # 5. Calcul de la position relative par rapport aux SMA
    df_ind['position_vs_SMA50'] = (df_ind['close'] - df_ind['SMA_50']) / df_ind['SMA_50'] * 100
    df_ind['position_vs_SMA200'] = (df_ind['close'] - df_ind['SMA_200']) / df_ind['SMA_200'] * 100
    
    return df_ind


def analyser_signal(df_ind: pd.DataFrame) -> dict:
    """
    Génère un signal à partir de la DERNIÈRE ligne (et de l'avant-dernière).
    Le filtre de tendance BLOQUE les entrées à contre-tendance, sans jamais
    créer un signal inverse.
    """
    dernier = df_ind.iloc[-1]
    precedent = df_ind.iloc[-2]
    
    analyse = {
        'prix': float(dernier['close']),
        'indicateurs': {},
        'signal': 'NEUTRE',
        'force': 0,
        'force_brute': 0,
        'raisons': [],
        'tendance': 'NEUTRE'  # ⭐ NOUVEAU : Indique la tendance de fond
    }
    
    # ------------------------------------------------------------
    # ÉTAPE 1 : Déterminer la tendance de fond (FILTRE SMA_50)
    # ------------------------------------------------------------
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
    
    # ------------------------------------------------------------
    # ÉTAPE 2 : Analyse technique classique (RSI, MACD, Bollinger)
    # ------------------------------------------------------------
    
    # RSI
    rsi = dernier['RSI']
    if not pd.isna(rsi):
        analyse['indicateurs']['RSI'] = round(float(rsi), 2)
        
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
        analyse['indicateurs']['MACD_Hist'] = round(float(macd_hist), 2)
        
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

    analyse['force_brute'] = analyse['force']
    
    # ------------------------------------------------------------
    # ÉTAPE 3 : FILTRE DE TENDANCE (le plus important !)
    # ------------------------------------------------------------
    
    # 🛑 RÈGLE N°1 : Ne JAMAIS acheter si tendance baissière
    if tendance in ('BAISSIERE', 'BAISSIERE_FORTE') and analyse['force'] > 0:
            analyse['force'] = 0
            analyse['raisons'].append(f"🛑 FILTRE SMA_50 : tendance {tendance}, ACHAT bloqué")
    
    # 🛑 RÈGLE N°2 : Ne JAMAIS vendre si tendance haussière forte
    if tendance == 'HAUSSIERE_FORTE' and analyse['force'] < 0:
        analyse['force'] = 0
        analyse['raisons'].append(f"🛑 FILTRE SMA_50 : tendance {tendance}, VENTE bloquée")
    
    # ------------------------------------------------------------
    # ÉTAPE 4 : Bonus de tendance (renforce les signaux dans le bon sens)
    # ------------------------------------------------------------
    
    # Si tendance haussière ET signal d'achat → bonus de force
    if tendance in ('HAUSSIERE', 'HAUSSIERE_FORTE') and analyse['force'] > 0:
        bonus = 15 if tendance == 'HAUSSIERE_FORTE' else 10
        analyse['force'] += bonus
        analyse['raisons'].append(f"✨ Bonus tendance {tendance} (+{bonus})")
    
    # Si tendance baissière ET signal de vente → bonus de force
    if tendance in ('BAISSIERE', 'BAISSIERE_FORTE') and analyse['force'] < 0:
        bonus = -15 if tendance == 'BAISSIERE_FORTE' else -10
        analyse['force'] += bonus
        analyse['raisons'].append(f"✨ Bonus tendance {tendance} ({bonus})")
    
    # ------------------------------------------------------------
    # ÉTAPE 5 : Signal final
    # ------------------------------------------------------------
    if analyse['force'] >= 25:
        analyse['signal'] = 'ACHAT'
    elif analyse['force'] <= -25:
        analyse['signal'] = 'VENTE'
    
    return analyse

def generer_signaux(df_ind: pd.DataFrame) -> list:
    """
    Calcule UNE FOIS le signal de chaque bougie (sans look-ahead : la bougie i
    n'utilise que les lignes 0..i). Les indicateurs doivent être calculés
    sur tout le DataFrame au préalable. signaux[0] vaut None.
    """
    signaux = [None] * len(df_ind)
    for i in range(1, len(df_ind)):
        signaux[i] = analyser_signal(df_ind.iloc[:i + 1])
    return signaux