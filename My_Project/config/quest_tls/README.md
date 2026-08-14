# Quest TLS

Quest/WebXR 服务只读取本目录下的两个文件：

- `cert.pem`
- `key.pem`

这两个本机文件已被 `.gitignore` 排除。更换机器或网络地址后，在工程根目录重新生成：

```bash
openssl req -x509 -newkey rsa:2048 -sha256 -nodes \
  -keyout config/quest_tls/key.pem \
  -out config/quest_tls/cert.pem \
  -days 825 \
  -subj "/CN=<host-name>" \
  -addext "subjectAltName=DNS:<host-name>,IP:<lan-ip>"
chmod 600 config/quest_tls/key.pem
```

Quest 访问地址必须与证书中的 DNS 或 IP SAN 一致。自签名证书需要在 Quest 端信任后才能作为 WebXR 安全上下文使用。
