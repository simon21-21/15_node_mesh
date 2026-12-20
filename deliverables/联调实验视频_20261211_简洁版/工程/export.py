from finish import *
if __name__=='__main__':
 if '--check-only' in sys.argv:
  verify()
 else:
  if '--renew' in sys.argv or not all(shot(k).is_file() for k in range(len(CUTS))):prepare()
  if not sound.is_file() or '--renew' in sys.argv:audio()
  render(range(len(NAMES)))
  join()
  verify()
