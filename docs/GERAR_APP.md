# Gerar e instalar o app

Comandos para o PowerShell do Windows. Nunca coloque senhas ou chaves em arquivos do repositório nem em conversas.

## 1. Conta Expo (necessária para tudo)

Crie em [expo.dev](https://expo.dev/signup). O plano gratuito inclui 15 versões Android e 15 iOS por mês (consultado em 25/12/2026).

```powershell
npm install -g eas-cli
cd mobile
npm ci
eas login
eas init
```

`eas init` cria o projeto na sua conta e mostra o identificador. Ele não é segredo. Como a configuração é dinâmica, guarde-o assim:

```powershell
eas env:create --name EXPO_PUBLIC_EAS_PROJECT_ID --value "SEU-ID" --environment development --environment preview --environment production --visibility plaintext
$env:EXPO_PUBLIC_EAS_PROJECT_ID = "SEU-ID"
```

## 2. Testar no celular Android, com a API no seu computador

É o caminho mais rápido. O celular e o computador precisam estar na mesma rede Wi-Fi.

```powershell
eas build --platform android --profile development
```

Abra o link no celular e instale. Depois, descubra o IP do computador com `ipconfig` e troque o exemplo abaixo:

```powershell
# Terminal 1, na pasta do projeto
alembic upgrade head
uvicorn main:app --host 0.0.0.0 --port 8000

# Terminal 2, na pasta mobile
$env:EXPO_PUBLIC_API_URL = "http://192.168.1.10:8000"
npx expo start --dev-client
```

Inclua o IP em `ALLOWED_HOSTS` no `.env`. Só o perfil `development` aceita `http://`.

## 3. Versão para outras pessoas testarem

Exige a API publicada com HTTPS ([DEPLOY.md](DEPLOY.md)).

```powershell
eas env:create --name EXPO_PUBLIC_API_URL --value "https://api.seudominio.com" --environment preview --environment production --visibility plaintext
eas build --platform android --profile preview
```

## 4. Publicar nas lojas

```powershell
eas build --platform all --profile production
eas submit --platform android --profile production
```

| Item | Google Play | App Store |
| --- | --- | --- |
| Conta | Taxa única de US$ 25 | Assinatura anual da Apple; confira o valor no site |
| Teste antes de publicar | Conta pessoal nova: 12 testadores por 14 dias seguidos | TestFlight, opcional |
| Privacidade | Formulário "Segurança dos dados" e link da política | Rótulos de privacidade e link da política |
| Exclusão da conta | No app **e** em uma página na web | No app |

Defina também, nos dois ambientes, `EXPO_PUBLIC_PRIVACY_URL` e `EXPO_PUBLIC_TERMS_URL`. Os links aparecem no login e nas Configurações.

**O identificador `app.caderneta.mobile` não pode mudar depois da primeira publicação.** Antes de publicar, pesquise "Caderneta" no [INPI](https://busca.inpi.gov.br/pePI/) e nas duas lojas.

Na Apple, ative "Declared Age Range" no identificador do app. No Google Play, preencha "Público-alvo e conteúdo".

## Roteiro de teste no aparelho (15 minutos)

1. Entrar, fechar o app e abrir de novo: continua conectado?
2. Configurações: ativar o bloqueio, sair por 1 minuto e voltar. Testar também uma digital errada.
3. Ver a lista de apps recentes: o conteúdo está escondido?
4. Fotografar uma nota com o bloqueio ativo: volta sem pedir a digital?
5. Cadastrar uma conta que vence amanhã, ativar os avisos em Dicas e conferir a notificação.
6. Trocar o celular para o modo escuro com o app aberto.
7. Tocar no olho em Hoje e visitar as cinco abas.
8. Exportar um PDF e uma imagem.
9. Conectar um banco fictício (`PLUGGY_SANDBOX=true`) com o bloqueio ativo: o banco devolve para o app?
10. Abrir as notícias e tocar em uma.

## Trocar o ícone

```powershell
pip install cairosvg fonttools pillow
python scripts/icons.py caderneta   # ou caderno, moeda, letras
```
