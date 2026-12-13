import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

type SummaryRow = {
  data: string;
  purpose: string;
  visibility: string;
};

const SUMMARY_ROWS: ReadonlyArray<SummaryRow> = [
  {
    data: "E-mail",
    purpose: "Identificar sua conta, enviar códigos de confirmação e recuperação e vincular login com Google ou GitHub.",
    visibility: "Só você (nunca público).",
  },
  {
    data: "Nome do candidato",
    purpose: "Exibir no certificado emitido quando você solicitar a emissão.",
    visibility: "Público apenas nos certificados que você emitir e compartilhar.",
  },
  {
    data: "Código enviado, execuções e entrevista",
    purpose: "Executar as verificações, conduzir a entrevista e gerar o relatório e o feedback.",
    visibility: "Só a sua conta (nunca público).",
  },
  {
    data: "Telemetria do desafio",
    purpose: "Orientar perguntas da entrevista sobre trechos colados e compor o Independence Score, sem reprovar sozinha.",
    visibility: "Uso interno na avaliação (nunca público).",
  },
  {
    data: "Câmera durante a prova",
    purpose: "Apoiar a integridade do ambiente de prova enquanto você resolve o desafio e a entrevista (somente vídeo, sem áudio).",
    visibility: "Só o seu navegador (nunca gravada, fotografada, enviada ou guardada).",
  },
  {
    data: "Resumo do certificado",
    purpose: "Permitir que um recrutador confirme a autenticidade pelo link ou QR Code.",
    visibility: "Quem tiver o link ou QR Code do certificado (fora de buscadores).",
  },
];

/**
 * The privacy policy body, shared between `/privacy` and the sign-up dialog. Pure markup, reading no session and
 * calling no API, so `/privacy` prerenders cleanly and opens even when FastAPI is down. Covers account data
 * (BR-011, BR-012, BR-013, BR-016), assessment data and challenge telemetry (BR-002, BR-004, BR-005, BR-006,
 * BR-007, BR-015, BR-020), and the public verification summary (BR-008, BR-009), without exposing internal
 * cookie names, token mechanics or infrastructure internals.
 */
export function PrivacyPolicyContent() {
  return (
    <div className="flex flex-col gap-10">
      <p className="max-w-prose text-base leading-relaxed text-pretty text-muted-foreground">
        Coletamos apenas os dados necessários para identificar sua conta, conduzir sua avaliação técnica e emitir seu
        certificado (LGPD). Seu código, a telemetria e as respostas da entrevista nunca são públicos.
      </p>

      <section aria-labelledby="privacy-summary-title" className="flex flex-col gap-4">
        <h2 id="privacy-summary-title" className="text-lg font-semibold tracking-tight">
          Em resumo: o que guardamos e quem vê
        </h2>

        <div className="hidden overflow-hidden rounded-xl border border-border bg-card sm:block">
          <Table>
            <TableCaption className="sr-only">Resumo dos dados tratados pelo attest.ai, finalidade e visibilidade</TableCaption>
            <TableHeader className="bg-muted/60">
              <TableRow>
                <TableHead scope="col" className="px-4 py-3">
                  Dado
                </TableHead>
                <TableHead scope="col" className="px-4 py-3">
                  Para que serve
                </TableHead>
                <TableHead scope="col" className="px-4 py-3">
                  Quem vê
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {SUMMARY_ROWS.map((row) => (
                <TableRow key={row.data}>
                  <TableCell className="px-4 py-3 align-top font-medium whitespace-normal">{row.data}</TableCell>
                  <TableCell className="px-4 py-3 align-top whitespace-normal text-muted-foreground">
                    {row.purpose}
                  </TableCell>
                  <TableCell className="px-4 py-3 align-top whitespace-normal text-muted-foreground">
                    {row.visibility}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>

        <dl className="divide-y divide-border rounded-xl border border-border bg-card sm:hidden">
          {SUMMARY_ROWS.map((row) => (
            <div key={row.data} className="flex flex-col gap-1.5 p-4">
              <dt className="text-sm font-medium">{row.data}</dt>
              <dd className="text-sm leading-relaxed text-pretty text-muted-foreground">{row.purpose}</dd>
              <dd className="text-xs text-foreground/80">
                <span className="text-muted-foreground">Quem vê: </span>
                {row.visibility}
              </dd>
            </div>
          ))}
        </dl>
      </section>

      <section aria-labelledby="privacy-account-title" className="flex max-w-prose flex-col gap-3">
        <h2 id="privacy-account-title" className="text-lg font-semibold tracking-tight">
          Dados da sua conta
        </h2>
        <p className="text-base leading-relaxed text-pretty text-muted-foreground">
          Para criar uma conta, pedimos seu <span className="text-foreground">e-mail</span> e uma senha, ou a entrada
          com Google ou GitHub. Sua senha é armazenada de forma protegida e nunca fica acessível em texto aberto. Quando
          você entra com Google ou GitHub, guardamos somente o identificador da sua conta no provedor e o e-mail
          confirmado por ele, sem armazenar acesso à sua conta nesses serviços.
        </p>
        <p className="text-base leading-relaxed text-pretty text-muted-foreground">
          Seu <span className="text-foreground">nome</span> não é exigido no cadastro: ele só é solicitado quando você
          pede a emissão de um certificado após ser aprovado, e passa a constar naquele certificado. Seu e-mail nunca
          aparece no certificado nem na página de verificação.
        </p>
      </section>

      <section aria-labelledby="privacy-assessment-title" className="flex max-w-prose flex-col gap-3">
        <h2 id="privacy-assessment-title" className="text-lg font-semibold tracking-tight">
          Dados da avaliação e o que registramos no desafio
        </h2>
        <p className="text-base leading-relaxed text-pretty text-muted-foreground">
          Em cada avaliação, guardamos o desafio gerado para você, o código enviado em cada parte, o resultado das
          verificações, as perguntas e respostas da entrevista, as três notas do relatório (Competência técnica,
          Raciocínio e Independence Score) e o feedback. Esses dados ficam restritos à sua conta.
        </p>
        <p className="text-base leading-relaxed text-pretty text-muted-foreground">
          Enquanto você resolve o desafio, registramos <span className="text-foreground">telemetria</span> no navegador:
          quando você cola texto no editor (e o trecho colado), quantas vezes sai da aba ou da janela e o tempo gasto.
          Esses dados são enviados junto com a sua solução. Sabemos que houve uma colagem, não de onde veio o texto. Isso não bloqueia o envio nem
          reprova ninguém por conta própria: serve apenas para orientar perguntas da entrevista sobre o que foi entregue
          e compor o Independence Score.
        </p>
        <p className="text-base leading-relaxed text-pretty text-muted-foreground">
          Antes de iniciar e durante o desafio e a entrevista, também pedimos acesso à{" "}
          <span className="text-foreground">câmera</span> (somente vídeo, sem áudio) para apoiar a integridade do
          ambiente da prova. A imagem aparece apenas em uma miniatura local para você no próprio navegador: ela nunca é
          gravada, fotografada, enviada aos nossos servidores nem guardada em nenhum lugar, e a câmera é desligada
          assim que você sai da prova.
        </p>
      </section>

      <section aria-labelledby="privacy-public-title" className="flex max-w-prose flex-col gap-3">
        <h2 id="privacy-public-title" className="text-lg font-semibold tracking-tight">
          O que aparece na página pública do certificado
        </h2>
        <p className="text-base leading-relaxed text-pretty text-muted-foreground">
          Um certificado só é emitido quando você solicita após uma avaliação aprovada. Quem abre o link ou o QR Code na
          página de verificação vê exclusivamente o certificado com seu nome, a trilha, a data de emissão, o
          identificador, o QR Code e se o certificado é válido. As notas aparecem apenas para você, na sua página de
          resultados.
        </p>
        <p className="text-base leading-relaxed text-pretty text-muted-foreground">
          A página de verificação é marcada para não aparecer em mecanismos de busca e jamais exibe seu e-mail, suas
          notas, seu código, as execuções, a telemetria, a entrevista ou o feedback.
        </p>
      </section>

      <section aria-labelledby="privacy-cookies-title" className="flex max-w-prose flex-col gap-3">
        <h2 id="privacy-cookies-title" className="text-lg font-semibold tracking-tight">
          Cookies e dados no navegador
        </h2>
        <p className="text-base leading-relaxed text-pretty text-muted-foreground">
          Não usamos cookies de publicidade, rastreadores entre sites nem ferramentas de analytics de terceiros. Usamos
          apenas cookies essenciais de sessão para manter você conectado enquanto usa a plataforma e concluir o login com
          Google ou GitHub.
        </p>
        <p className="text-base leading-relaxed text-pretty text-muted-foreground">
          No seu próprio navegador, guardamos temporariamente o rascunho do código enquanto você resolve o desafio e o
          e-mail informado enquanto você conclui a confirmação por código. O código só sai do navegador quando você
          executa uma parte ou entrega a solução, e o rascunho é apagado assim que sua solução é enviada.
        </p>
      </section>

      <section aria-labelledby="privacy-processors-title" className="flex max-w-prose flex-col gap-3">
        <h2 id="privacy-processors-title" className="text-lg font-semibold tracking-tight">
          Serviços de terceiros
        </h2>
        <p className="text-base leading-relaxed text-pretty text-muted-foreground">
          Para operar a certificação, compartilhamos apenas o mínimo necessário com três categorias de operadores:
        </p>
        <ul className="flex list-disc flex-col gap-2 pl-5 text-base leading-relaxed text-pretty text-muted-foreground">
          <li>
            <span className="text-foreground">Provedores de inteligência artificial:</span> recebem o código enviado, o
            resultado das verificações, a telemetria e as respostas da entrevista — sem seu nome e sem seu e-mail — para
            formular perguntas sobre suas decisões, apoiar a avaliação e redigir o feedback.
          </li>
          <li>
            <span className="text-foreground">Execução e hospedagem em nuvem:</span> processam a execução isolada das
            soluções e armazenam os dados da conta, das avaliações e dos certificados, podendo operar em servidores fora
            do Brasil (como nos Estados Unidos).
          </li>
          <li>
            <span className="text-foreground">Envio de e-mails transacionais:</span> recebe seu endereço de e-mail
            apenas para entregar códigos de confirmação, recuperação de senha e avisos de segurança da conta.
          </li>
        </ul>
        <p className="text-base leading-relaxed text-pretty text-muted-foreground">
          Na tela do desafio, seu navegador também carrega o editor de código de uma rede pública de distribuição e, se
          você abrir a documentação da trilha, a página oficial do DuckDB, do Python ou do TypeScript. Esses sites
          recebem o que todo site recebe de um visitante, como seu endereço IP, e podem usar cookies próprios, segundo
          as políticas deles. Não enviamos a eles seu nome, seu e-mail nem seu código.
        </p>
      </section>

      <section aria-labelledby="privacy-rights-title" className="flex max-w-prose flex-col gap-3">
        <h2 id="privacy-rights-title" className="text-lg font-semibold tracking-tight">
          Seus direitos e contato (LGPD)
        </h2>
        <p className="text-base leading-relaxed text-pretty text-muted-foreground">
          O <span className="text-foreground">attest.ai</span> é uma prova de conceito aberta de certificação técnica.
          Na própria aplicação você pode encerrar sua sessão a qualquer momento, abandonar uma avaliação em andamento e
          decidir se deseja emitir e compartilhar o certificado de uma avaliação aprovada.
        </p>
        <p className="text-base leading-relaxed text-pretty text-muted-foreground">
          A remoção direta de certificado emitido e a exclusão de conta pela interface fazem parte das próximas etapas
          previstas para o produto. Enquanto esses controles diretos não estiverem abertos na tela, solicitações sobre
          seus dados pessoais (acesso, correção ou eliminação nos termos da LGPD) podem ser encaminhadas à equipe
          mantenedora pelo repositório oficial do projeto em{" "}
          <a
            href="https://github.com/ProgramadoresSemPatria/attest-ai"
            target="_blank"
            rel="noopener noreferrer"
            className="font-medium wrap-anywhere text-link underline underline-offset-4 hover:no-underline focus-visible:rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          >
            github.com/ProgramadoresSemPatria/attest-ai
          </a>
          . O repositório é público: ao abrir a solicitação, não inclua seu e-mail, seu nome nem outros dados pessoais.
          Diga apenas o que deseja, e a equipe combina com você um canal privado para continuar.
        </p>
      </section>
    </div>
  );
}
