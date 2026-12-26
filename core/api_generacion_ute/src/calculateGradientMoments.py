from calculateSingleMoment import calculateSingleMoment

def calculateGradientMoments(gx, gy, sys, moment_name="CÁLCULO"):
    """
    Calcular momentos de gradiente en mT·ms/m
    """
    mx = calculateSingleMoment(gx, 'X', sys)
    my = calculateSingleMoment(gy, 'Y', sys)
    
    print(f'   📊 {moment_name} - Total: {(mx**2 + my**2)**0.5:.3f} mT·ms/m')
    
    return mx, my
