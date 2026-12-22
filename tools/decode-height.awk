function hex(h,  i,n,c){n=0;h=toupper(h);for(i=1;i<=length(h);i++){c=index("0123456789ABCDEF",substr(h,i,1))-1;n=n*16+c};return n}
# Decode FlexiSpot height frames (type 0x12, three 7-segment digits) from ESPHome uart debug logs.
# Usage: grep "9B:07:12" log.txt | sed 's/^\[\([^]]*\)\].*<<< /\1 /' | awk -f tools/decode-height.awk
# Prints "<time> <height>" each time the height changes.
function d(h,  v){ v=hex(h); dp=(v>=128); v=v%128
  m["3F"]=0;m["06"]=1;m["5B"]=2;m["4F"]=3;m["66"]=4;m["6D"]=5;m["7D"]=6;m["07"]=7;m["7F"]=8;m["6F"]=9
  return m[sprintf("%02X",v)] }
/9B:07:12/ { split($NF,b,":"); t=$1
  a=d(b[4]); p1=dp; c=d(b[5]); p2=dp; e=d(b[6])
  s = p2 ? a c "." e : a c e
  if (s!=last) { print t, s; last=s } }
